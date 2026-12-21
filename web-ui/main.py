#!/usr/bin/env python3
"""
Flask Web UI for Digital Signage
Streams video frames from MediaMTX server and displays them in a web interface
"""

import os
import cv2
import time
import threading
import requests
from flask import Flask, render_template, Response, jsonify, request
import logging
from datetime import datetime
import paho.mqtt.client as mqtt
import json
from queue import Queue
import numpy as np
from io import BytesIO
import csv
import base64
import random
import unicodedata
from PIL import Image
import uuid
import events

AIG_SERVER_URL = os.getenv('AIG_SERVER_URL', 'http://aig-server:5003')
AIG_DYNAMIC_AD_ENDPOINT = f"{AIG_SERVER_URL}/aig/minf/"
AIG_DYNAMIC_VIDEO_AD_ENDPOINT = f"{AIG_SERVER_URL}/aig/mvid/"
AIG_PREDEFINED_AD_STORE_ENDPOINT = f"{AIG_SERVER_URL}/ase/predef/"
AIG_PREDEFINED_AD_QUERY_ENDPOINT = f"{AIG_SERVER_URL}/ase/predef/query/ad"
AIG_INFERENCE_DEVICE = (os.getenv('AIG_INFERENCE_DEVICE', 'GPU')).upper()  # Default to GPU if not specified
# Separate from AIG_INFERENCE_DEVICE so it can track the AIG server's independently configured
# preloaded video model device (AIG_VIDEO_MODEL_DEVICE); reusing AIG_INFERENCE_DEVICE here would send
# a mismatched device on every video request whenever the two are configured differently, forcing the
# AIG server to rebuild the (heavy) video pipeline from disk instead of reusing the warm singleton.
AIG_VIDEO_INFERENCE_DEVICE = (os.getenv('AIG_VIDEO_INFERENCE_DEVICE', 'GPU')).upper()

# Video ads are MCP-triggered only (never from the camera-driven flow), generated in a single AIG
# call (Text2VideoPipeline/LTX-Video) which already produces temporally-related frames, then loops
# continuously for the whole VIDEO_AD_DISPLAY_SECONDS the ad stays live on screen. Must match
# AIG_VIDEO_LOOP_SECONDS on the aig-server side.
VIDEO_AD_DISPLAY_SECONDS = int(os.getenv('VIDEO_AD_DISPLAY_SECONDS', 5))
# Motion-oriented suffix for the video model, replacing the image model's static/centered/isolated-on-
# white suffix, which produced blank-looking clips when reused for LTX-Video (a video model interprets
# "isolated, dead-center, still" quite literally, leaving little room for actual motion).
VIDEO_AD_STYLE_SUFFIX = "subtle natural motion, gentle camera drift, soft realistic movement, " \
                        "steam or light shimmer where appropriate, commercial product video, smooth cinematic motion, 8k, crisp detail"
PRE_DEFINED_ADS_DIR = '/app/pre-defined-ads'
# Max time an agent (trigger_ad/select_dynamic_ad) call will retry acquiring _generation_lock before
# giving up, since the camera loop can hold/reacquire it almost continuously; paired with the camera
# loop yielding whenever an agent is waiting (see agent_wants_generation_lock()) so this window is
# normally enough for the agent to get a turn without starving the camera indefinitely. Comfortably
# above observed single-image generation time (~4s on CPU for SDXL-Turbo) so a request that arrives
# just after generation started still gets a turn instead of timing out on the current holder alone.
AGENT_LOCK_WAIT_SECONDS = 6.0
# Keeps stage timing, trace logs and browser reporting out of the normal serving path
BENCHMARK_MODE = os.getenv('BENCHMARK_MODE', 'false').strip().lower() == 'true'
# Time a label must be absent before its next detection counts as a new product_detected event
DETECTION_EVENT_COOLDOWN_SECONDS = float(os.getenv('QSR_EVENT_DETECTION_COOLDOWN_SECONDS', 60))
# Context rules for select_dynamic_ad (MCP action); empty dict means the feature is unavailable
context_rules = {}
# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

AIG_SERVER_ACTIVE = False

# Product Associations Dictionary
product_associations = {}
product_association_lookup = {}
# Generate ads for detected objects that have no row in ProductAssociations.csv (used for live cameras).
ALLOW_UNKNOWN_PRODUCTS = os.getenv('AD_ALLOW_UNKNOWN_PRODUCTS', 'false').lower() == 'true'
# Product -> provisioned predefined video ad info (path/mimetype/duration), if any
product_video_paths = {}


def normalize_product_key(name):
    """Normalize labels so MQTT detections match CSV product names."""
    if not name:
        return ""
    return name.strip().lower().replace("-", " ").replace("_", " ")


def _is_blank(text):
    """True if text has no visible content once whitespace and invisible/format unicode characters
    (zero-width space, BOM, etc. - unicode category 'Cf') are discarded. Plain str.strip() alone
    treats such characters as content, which would let a caller dodge required/exclusivity checks."""
    if not text:
        return True
    return all(ch.isspace() or unicodedata.category(ch) == 'Cf' for ch in text)


def resolve_product_label(label):
    """Map an incoming label to a known CSV product key, if available."""
    normalized_label = normalize_product_key(label)
    return product_association_lookup.get(normalized_label)


def emit_image_ad_displayed(product, trace, trigger):
    """Emit ad_displayed for an image ad that just went live; trace is Ad_Generator.last_ad_trace."""
    variant = 'predefined' if trace and trace.get('path') == 'predefined' else 'generated'
    events.emit(events.AD_DISPLAYED, product=product, variant=variant, media='image', trigger=trigger)

def _get_video_duration_seconds(path):
    """Return an mp4/video file's duration in seconds, or None if it can't be read."""
    cap = cv2.VideoCapture(path)
    try:
        if not cap.isOpened():
            return None
        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        if not fps or fps <= 0 or not frame_count or frame_count <= 0:
            return None
        return frame_count / fps
    finally:
        cap.release()


def _get_animated_image_duration_seconds(path):
    """Return an animated GIF/WEBP file's total playback duration in seconds, or None if it can't be read."""
    try:
        img = Image.open(path)
        if not getattr(img, "is_animated", False):
            return None
        total_ms = 0
        for frame_index in range(img.n_frames):
            img.seek(frame_index)
            total_ms += img.info.get('duration', 0)
        return (total_ms / 1000.0) if total_ms > 0 else None
    except Exception:
        return None


# Predefined video ad file extension -> mimetype; anything else is rejected at load time
PRE_DEFINED_VIDEO_MIMETYPES = {
    '.mp4': 'video/mp4',
    '.webp': 'image/webp',
    '.gif': 'image/gif',
}


def load_product_associations(csv_path):
    """Load product associations from CSV file into dictionary"""
    global product_associations, product_association_lookup, product_video_paths
    try:
        product_associations = {}
        product_association_lookup = {}
        product_video_paths = {}
        with open(csv_path, 'r') as file:
            reader = csv.DictReader(file)
            for row in reader:
                primary_product = row['primary_product']
                normalized_primary = normalize_product_key(primary_product)
                product_association_lookup[normalized_primary] = primary_product
                
                # Initialize list if primary product not in dict
                if primary_product not in product_associations:
                    product_associations[primary_product] = []
                
                # Add association details
                product_associations[primary_product].append({
                    'price': row['price'],
                    'unit': row['unit'],
                    'weight': row['weight'],
                    'cross_sell_discount': row['cross_sell_discount'],
                    'promo_details': row['promo_details'],
                    'slogan': row['slogan'],
                    'associated_cross_sell': row['associated_cross_sell'],
                    'dynamic_ad_prompt': row['dynamic_ad_prompt']
                })
                pre_defined_ad = row.get('pre_defined_ad_image', None)
                if pre_defined_ad:
                    try:
                        logger.info(f"Saving pre-defined ad for {primary_product}: {pre_defined_ad}")
                        # Read the pre-defined ad image from file
                        pre_defined_ad_path = os.path.join('/app/pre-defined-ads', pre_defined_ad)
                        if os.path.exists(pre_defined_ad_path):
                            with open(pre_defined_ad_path, 'rb') as img_file:
                                pre_defined_ad_data = base64.b64encode(img_file.read()).decode('utf-8')
                        else:
                            logger.warning(f"Pre-defined ad file not found: {pre_defined_ad_path}")
                            pre_defined_ad_data = None

                        if pre_defined_ad_data:
                            aig_payload = {
                                "description": f"{primary_product} and {row['associated_cross_sell']}",
                                "imgb64": pre_defined_ad_data,
                                "source": "Provisioning Script"
                                }
                            aig_response = requests.post(
                                    AIG_PREDEFINED_AD_STORE_ENDPOINT,
                                    headers={
                                        'accept': 'application/json',
                                        'Content-Type': 'application/json'
                                    },
                                    json=aig_payload,
                                    timeout=15
                                )
                            if aig_response.status_code == 200:
                                logger.info(f"Successfully stored pre-defined ad for {primary_product}")
                            else:
                                logger.warning(f"Failed to store pre-defined ad for {primary_product}: {aig_response.status_code}")
                    except Exception as e:
                        logger.error(f"Error storing pre-defined ad for {primary_product}: {str(e)}")

                pre_defined_ad_video = row.get('pre_defined_ad_video', None)
                if pre_defined_ad_video:
                    video_path = os.path.join(PRE_DEFINED_ADS_DIR, pre_defined_ad_video)
                    ext = os.path.splitext(video_path)[1].lower()
                    mimetype = PRE_DEFINED_VIDEO_MIMETYPES.get(ext)
                    if not os.path.exists(video_path):
                        logger.warning(f"Pre-defined video ad file not found: {video_path}")
                    elif mimetype is None:
                        logger.warning(f"Unsupported pre-defined video ad extension '{ext}' (expected .mp4/.webp/.gif), skipping: {video_path}")
                    else:
                        duration = (_get_video_duration_seconds(video_path) if mimetype == 'video/mp4'
                                    else _get_animated_image_duration_seconds(video_path))
                        if duration is None:
                            logger.warning(f"Could not read pre-defined video ad, skipping: {video_path}")
                        elif duration > VIDEO_AD_DISPLAY_SECONDS + 0.5:
                            logger.warning(f"Pre-defined video ad exceeds {VIDEO_AD_DISPLAY_SECONDS}s ({duration:.1f}s), skipping: {video_path}")
                        else:
                            logger.info(f"Registered pre-defined video ad for {primary_product}: {pre_defined_ad_video}")
                            product_video_paths[primary_product] = {'path': video_path, 'duration': duration, 'mimetype': mimetype}
        return True
    except Exception as e:
        logger.error(f"Failed to load product associations: {str(e)}")
        return False

# MQTT Configuration
MQTT_BROKER = os.getenv('MQTT_BROKER', 'ia-mqtt-broker')
MQTT_PORT = int(os.getenv('MQTT_PORT', 1883))
MQTT_TOPIC = os.getenv('MQTT_TOPIC', 'yolo_od_results')

# Store latest MQTT messages
mqtt_messages = []
mqtt_messages_lock = threading.Lock()


# Queue for processing MQTT messages
message_queue = Queue()

class SelectionCandidates(list):
    def __init__(self, labels, frame_id, frame_time_ns=None):
        super().__init__(labels)
        self.frame_id = frame_id
        self.frame_time_ns = frame_time_ns
        self.enqueued_ns = time.perf_counter_ns()

class Ad_Generator(threading.Thread):
    """Process messages from queue in a separate thread"""
    
    def __init__(self):
        super().__init__()
        self.running = False
        self.http_session = requests.Session()
        self.last_generated_ad = None
        self.time_taken_last_generated_ad = 0
        logger.info("Ad_Generator thread initialized")
        self.last_known_height = 600 # Default height until received from browser
        self.last_known_width = 480 # Default width until received from browser
        self.list_of_clients = []
        self.last_generated_timestamp = None
        self.last_processed_item = []
        self.last_selected_item = None
        self.product_generation_count = {}
        self.last_association_index_by_label = {}
        self.time_to_display_ad = int(os.getenv('TIME_TO_DISPLAY_AD_SECONDS', 5))
        self.agent_override_ad = None
        self.agent_override_until = 0.0
        self.agent_override_item = None
        self.agent_override_generating = False  # True while background generation is in progress
        self.agent_override_cancelled = False  # True if clear_ad was called while the above was still generating
        self.override_epoch = 0  # bumped by clear_agent_override to invalidate in-flight generations
        self._generation_lock = threading.Lock()  # prevents camera and agent from generating simultaneously
        # Lets a waiting agent call (trigger_ad/select_dynamic_ad) signal the camera loop to skip its
        # turn for _generation_lock instead of racing it; a count (not a bool) so two overlapping agent
        # calls can't have one clear the signal while the other is still waiting.
        self._agent_lock_waiters = 0
        self._agent_lock_waiters_guard = threading.Lock()
        # Video ad state (MCP-triggered only); kept fully separate from the image agent_override_* state.
        # bytes+mimetype are combined into one attribute so updates are a single atomic reference swap
        # (two separate attributes could let a concurrent poll observe new bytes with a stale mimetype).
        self.video_override_media = None  # (bytes, mimetype, generation_label) or None
        self.video_override_until = 0.0
        self.video_override_item = None
        self.video_override_generating = False
        self.video_override_cancelled = False  # True if clear_ad was called while the above was still generating
        self.video_override_epoch = 0  # bumped by clear_agent_override to invalidate in-flight video generations
        self.video_list_of_clients = []
        self._video_generation_lock = threading.Lock()
        self._state_lock = threading.Lock()  # guards published ad bytes and their trace metadata as one unit
        self.ad_sequence = 0
        self.ad_ready_ns = None
        self.last_ad_trace = None
        # slot -> (product, trace, trigger) of an image ad generated but not yet served to a client.
        # Always read and written under _state_lock, together with the state that makes the ad servable.
        self.pending_display_events = {'camera': None, 'agent': None}
        self._override_shown = False  # set while an agent image ad is served, to re-deliver the camera ad once it ends
        self._video_shown = False  # same for a video ad, which the browser would otherwise keep looping

    def generate_agent_advertisement(self, label, associations):
        """Generate an agent ad without touching the camera-driven ad that resumes when the override ends.

        Returns (image bytes or None, trace, time-taken label). Hold _generation_lock."""
        return self.generate_advertisement(label, associations, check_predefined=True, dummy_ad=False, publish=False)

    def set_agent_override(self, ad, seconds, product, trace, epoch):
        """Make ad the live agent override and queue its ad_displayed event (none without a trace).

        Returns False, installing nothing, if override_epoch moved on since epoch was read."""
        with self._state_lock:
            if self.override_epoch != epoch:
                return False
            self.pending_display_events['agent'] = (product, trace, 'agent') if trace else None
            self.agent_override_ad = ad
            self.agent_override_until = time.time() + seconds
            self.agent_override_item = product
        return True

    def _take_display_event(self, slot, ad_id=None):
        """Pop the slot's pending event; with ad_id, only if it belongs to that ad. Hold _state_lock."""
        pending = self.pending_display_events[slot]
        if pending is None or (ad_id is not None and pending[1]['ad_id'] != ad_id):
            return None
        self.pending_display_events[slot] = None
        return pending

    def _signal_agent_wants_lock(self):
        """Called by an agent call before it starts trying to acquire _generation_lock, so the camera
        loop can back off instead of racing it. Must be paired with _clear_agent_wants_lock in a finally."""
        with self._agent_lock_waiters_guard:
            self._agent_lock_waiters += 1

    def _clear_agent_wants_lock(self):
        """Undo _signal_agent_wants_lock once the agent call is done waiting (whether it got the lock or not)."""
        with self._agent_lock_waiters_guard:
            self._agent_lock_waiters = max(0, self._agent_lock_waiters - 1)

    def agent_wants_generation_lock(self):
        """True while at least one agent call is actively trying to acquire _generation_lock."""
        return self._agent_lock_waiters > 0

    def run(self):
        """Main thread loop to process messages from queue"""
        self.running = True
        logger.info("Ad_Generator thread started")
        
        while self.running:
            try:
                global message_queue
                if not message_queue.empty():
                    label_set = message_queue.get(timeout=1)
                    queue_wait_ms = ((time.perf_counter_ns() - label_set.enqueued_ns) / 1_000_000
                                     if isinstance(label_set, SelectionCandidates) else None)
                    # Skip camera generation while agent is generating (or waiting to generate) to give
                    # trigger_ad/select_dynamic_ad a fair shot at _generation_lock instead of racing them
                    if self.agent_override_generating or self.agent_wants_generation_lock():
                        message_queue.task_done()
                        continue
                    if (self.last_generated_timestamp is None or (time.time() - self.last_generated_timestamp) > self.time_to_display_ad):
                        item = self.find_product_for_ad_generation(label_set)
                        if item is None:
                            message_queue.task_done()
                            continue
                        global product_associations
                        associations = product_associations.get(item, None)
                        # Prepare the API payload for AIG server
                        if not associations:
                            logger.warning(f"No associations found for product: {item}. Using default ad parameters.")
                        with self._generation_lock:
                            self.generate_advertisement(item, associations, check_predefined=True, dummy_ad=False,
                                                        camera_event=True)
                            trace = self.last_ad_trace
                        self.last_generated_timestamp = time.time()
                        if BENCHMARK_MODE and trace:
                            frame_time_ns = getattr(label_set, 'frame_time_ns', None)
                            logger.info("WEB_UI_AD_TRACE %s", json.dumps({
                                'frame_id': getattr(label_set, 'frame_id', None),
                                'item': item,
                                'queue_wait_ms': queue_wait_ms,
                                **trace,
                                'frame_to_ad_ready_ms': ((trace['ready_ns'] - frame_time_ns) / 1_000_000
                                                         if isinstance(frame_time_ns, int) else None),
                            }))
                    elif BENCHMARK_MODE and isinstance(label_set, SelectionCandidates):
                        cooldown_remaining_ms = max(
                            0.0,
                            (self.last_generated_timestamp + self.time_to_display_ad - time.time()) * 1000,
                        )
                        logger.info("WEB_UI_AD_COOLDOWN %s", json.dumps({
                            'frame_id': label_set.frame_id,
                            'queue_wait_ms': queue_wait_ms,
                            'cooldown_remaining_ms': cooldown_remaining_ms,
                        }))
                    message_queue.task_done()
                else:
                    time.sleep(0.1)
            except Exception as e:
                logger.error(f"Error in Ad_Generator thread: {str(e)}")
                time.sleep(1)

    def get_product_max_price(self, item):
        """Return the max configured price for a product, used for first-time prioritization."""
        global product_associations
        associations = product_associations.get(item, [])
        max_price = -1.0
        for assoc in associations:
            try:
                price = float(assoc.get('price', 0))
                if price > max_price:
                    max_price = price
            except (TypeError, ValueError):
                continue
        return max_price

    def find_high_priced_candidate(self, candidate_items):
        """Select highest-priced item from candidates."""
        if not candidate_items:
            return None
        max_price = -1.0
        best_items = []
        for item in candidate_items:
            price = self.get_product_max_price(item)
            if price > max_price:
                max_price = price
                best_items = [item]
            elif price == max_price:
                best_items.append(item)
        # Tie-breaking is for ad selection, not security.
        return random.choice(best_items) if best_items else None  # nosec B311

    def find_rotating_candidate(self, candidate_items):
        """Rotate among candidates by preferring less-shown products and avoiding immediate repeats."""
        if not candidate_items:
            return None

        pool = list(candidate_items)
        if self.last_selected_item and len(pool) > 1:
            non_repeating = [item for item in pool if item != self.last_selected_item]
            if non_repeating:
                pool = non_repeating

        min_count = min(self.product_generation_count.get(item, 0) for item in pool)
        least_shown = [item for item in pool if self.product_generation_count.get(item, 0) == min_count]
        # Product rotation is not security-sensitive.
        return random.choice(least_shown)  # nosec B311

    def choose_association_index(self, label, associations):
        """Choose an association variant while avoiding repeating the previous variant for the same label."""
        if not associations:
            return 0

        if len(associations) == 1:
            self.last_association_index_by_label[label] = 0
            return 0

        last_index = self.last_association_index_by_label.get(label)
        candidate_indices = list(range(len(associations)))
        if last_index in candidate_indices:
            candidate_indices.remove(last_index)

        # Ad-variant rotation is not security-sensitive.
        selected_index = random.choice(candidate_indices if candidate_indices else list(range(len(associations))))  # nosec B311
        self.last_association_index_by_label[label] = selected_index
        return selected_index

    def find_product_for_ad_generation(self, processed_item):
        """Determine which product to generate ad for from label set"""
        global product_associations

        selection_start = time.perf_counter_ns()
        lookup_ns = 0
        normalization_ns = 0
        dedup_ns = 0
        resolved_items = []
        logger.info(f"Processing detected labels for ad selection: {processed_item}")
        for item in processed_item:
            stage_start = time.perf_counter_ns()
            normalized = normalize_product_key(item)
            normalization_ns += time.perf_counter_ns() - stage_start
            stage_start = time.perf_counter_ns()
            resolved = product_association_lookup.get(normalized)
            if (not resolved or resolved not in product_associations) and ALLOW_UNKNOWN_PRODUCTS and normalized:
                # Live camera: any detected object gets an ad built from its label alone
                resolved = normalized
            elif not resolved or resolved not in product_associations:
                lookup_ns += time.perf_counter_ns() - stage_start
                continue
            lookup_ns += time.perf_counter_ns() - stage_start
            stage_start = time.perf_counter_ns()
            if resolved not in resolved_items:
                resolved_items.append(resolved)
            dedup_ns += time.perf_counter_ns() - stage_start

        def record_selection():
            if not BENCHMARK_MODE:
                return
            logger.info("WEB_UI_PRODUCT_SELECTION %s", json.dumps({
                'frame_id': getattr(processed_item, 'frame_id', None),
                'product_key_normalization_ms': normalization_ns / 1_000_000,
                'csv_lookup_ms': lookup_ns / 1_000_000,
                'product_deduplication_ms': dedup_ns / 1_000_000,
                'selector_total_ms': (time.perf_counter_ns() - selection_start) / 1_000_000,
                'candidate_count': len(resolved_items),
            }))

        if not resolved_items:
            logger.debug(f"No known products found in labels: {processed_item}")
            self.last_processed_item = []
            record_selection()
            return None

        new_identified_items = [item for item in resolved_items if item not in self.last_processed_item]
        logger.info(f"Resolved labels for ad selection: {resolved_items}; newly identified: {new_identified_items}")

        selection_pool = new_identified_items if new_identified_items else resolved_items
        never_generated = [item for item in selection_pool if self.product_generation_count.get(item, 0) == 0]
        logger.info(f"Selection candidates: {selection_pool}; first-time candidates: {never_generated}")

        if never_generated:
            selected_item = self.find_high_priced_candidate(never_generated)
            logger.info(f"First-time selection mode (high price): {selected_item}")
        else:
            selected_item = self.find_rotating_candidate(selection_pool)
            logger.info(f"Rotation selection mode: {selected_item}")

        self.last_processed_item = resolved_items

        if selected_item:
            self.last_selected_item = selected_item
            self.product_generation_count[selected_item] = self.product_generation_count.get(selected_item, 0) + 1
            logger.info(f"Selected item for ad generation: {selected_item}")
            record_selection()
            return selected_item

        logger.debug("No eligible item selected for ad generation")
        record_selection()
        return None
                
    def scaled(self, val, scale, min_val=None, max_val=None):
        """
        Scale UI values based on resolution with safety clamps
        """
        v = int(val * scale)
        if min_val is not None:
            v = max(v, min_val)
        if max_val is not None:
            v = min(v, max_val)
        return v
                
    def _build_aig_payload(self, label, associations, style_suffix=None):
        """Build the AIG request payload (description + price/promo/logo/slogan/frame) for an item.
        Shared by the image (generate_advertisement) and video (generate_video_ad) generation paths.
        style_suffix overrides the default static-photo suffix; the video path needs motion-oriented
        phrasing instead, since the default suffix describes a still, centered product photo."""
        association_index = self.choose_association_index(label, associations)
        if style_suffix is None:
            style_suffix = "perfectly dead-center, surrounded by vast white negative space, minimalist composition with wide margins, " \
                            "isolated on a pure white seamless background, high-key studio lighting, 8k, crisp detail, sharp focus"
        description = associations[association_index]['dynamic_ad_prompt'] + style_suffix \
            if associations else f"A high-quality 35mm photo featuring {label}, 8k resolution with height {self.last_known_height} and width {self.last_known_width}"

        pre_defined_ad_description = f"{label} and {associations[association_index]['associated_cross_sell']}"  if associations else f"{label}"

        base_dim = min(self.last_known_width, self.last_known_height)
        scale = base_dim / 1080.0

        factor = {
            "small": 0.04,
            "normal": 0.05,
            "large": 0.06
        }

        aig_payload = {
            "description": description,                
            # ---------------- PRICE (BOTTOM RIGHT)
            "price_details": {
                "price": ("$" + associations[association_index]['price'] + associations[association_index]["unit"]) if associations else "0.5 $/lb",

                "align": "right",
                "valign": "bottom",

                # same as working JSON → scaled
                "marperc_from_border": 2,
                "font_size": 18,
                "line_width": (len(associations[association_index]['price']) + 1) if associations else 5,

                "price_color": "white",
                "price_in_circle": True,
                "price_circle_color": "black"
            },
            # ---------------- PROMO (BOTTOM CENTER)
            "promo_details": {
                "promo_text": associations[association_index]['promo_details'] if associations else "Special Offer - Check out our latest deals!",
                "text_color": "white",
                "rect_color": "black",
                "rect_padding": max(10, min(30, len(associations[association_index]['promo_details']) // 4)) if associations else 20,
                "rect_radius": 8,

                "align": "center",
                "valign": "bottom",

                # 👇 PROMO must be ABOVE frame
                "marperc_from_border": 3,

                "font_size": self.scaled(factor["normal"] * base_dim, 1.0, min_val=12, max_val=18),
                "line_width": self.scaled(factor["small"] * base_dim, 1.0, min_val=12, max_val=18)
            },

            # ---------------- LOGO (TOP LEFT)
            "logo_details": {
                "align": "left",
                "valign": "top",
                "logo_percentage": self.scaled(25, scale, min_val=15, max_val=35),
                "margin_px": self.scaled(10, scale, min_val=6, max_val=30)
            },

            # ---------------- SLOGAN (ABOVE PROMO)
            "slogan_details": {
                "slogan_text": associations[association_index]['slogan']
                    if associations else "Freshness You Can Trust",

                "text_color": "white",
                "align": "right",
                "valign": "top",

                # 👇 MUST be higher than promo
                "marperc_from_border": 2,

                "font_size":  self.scaled(factor["normal"] * base_dim, 1.0, min_val=12, max_val=18),
                "line_width": self.scaled(factor["small"] * base_dim, 1.0, min_val=12, max_val=18)
            },

            # ---------------- FRAME
            "framed_details": {
                "activate": True,
                "marperc_from_border": self.scaled(2, scale, min_val=1, max_val=4)
            }
        }
        return aig_payload, description, pre_defined_ad_description

    def generate_advertisement(self, label, associations, check_predefined=False, dummy_ad=False, camera_event=False, publish=True):
        """Process individual message from queue.

        Returns (image bytes, trace, time-taken label), or (None, None, None) on failure. With publish=False the
        camera-driven ad state is left untouched, so an agent ad never reaches a client as a camera ad."""
        result = (None, None, None)
        try:

            logger.info(f"Detected object: {label}, {len(associations) if associations else 0} associations found")
            aig_payload, description, pre_defined_ad_description = self._build_aig_payload(label, associations)
            logger.info(f"Generating advertisement for product: {label} ")
            
            # Make API call to AIG server
            aig_response = None
            total_start_time = time.time()
            data_available_predefined = False
            recvd_img = False
            new_ad = None
            predefined_http_elapsed = 0.0
            dynamic_http_elapsed = 0.0
            response_copy_elapsed = 0.0
            response_size_kb = 0.0

            if check_predefined:
                logger.info(f"Checking for pre-defined advertisement for product: {label} {pre_defined_ad_description}")
                aig_payload["query"] = pre_defined_ad_description
                aig_payload["n_results"] = 1
                aig_payload["use_default_ad_onempty"] = False
                predefined_http_start = time.time()
                aig_response = self.http_session.post(
                    AIG_PREDEFINED_AD_QUERY_ENDPOINT,
                    headers={
                        'accept': 'application/json',
                        'Content-Type': 'application/json'
                    },
                    json=aig_payload,
                    timeout=15
                )
                predefined_http_elapsed = time.time() - predefined_http_start

                if aig_response.status_code == 200:
                    logger.debug(f"Pre-defined advertisement query successful for product: {label}")
                    content = aig_response.json()
                    
                    if len(content) > 0:
                        content_b64 = content[0].get('imgb64', None)
                        if content_b64:
                            data_available_predefined = True
                            recvd_img = True
                            decoded_bytes = base64.b64decode(content_b64)
                            new_ad = decoded_bytes
                            logger.info(f"Pre-defined advertisement found for product: {label}")
                else:
                    logger.error(f"AIG pre-defined ad query server error: {aig_response.status_code} (roundtrip {predefined_http_elapsed:.2f} seconds)")
            
            if not data_available_predefined:
                logger.info(f"Pre-defined advertisement not found for product: {label}, Generating dynamic advertisement.")
                aig_payload["description"] = description
                aig_payload["device"] = AIG_INFERENCE_DEVICE if AIG_INFERENCE_DEVICE.upper() in {"CPU", "GPU", "NPU"} else "GPU"
                dynamic_http_start = time.time()
                aig_response = self.http_session.post(
                    AIG_DYNAMIC_AD_ENDPOINT,
                    headers={
                        'accept': 'application/json',
                        'Content-Type': 'application/json'
                    },
                    json=aig_payload,
                    timeout=400
                )
                dynamic_http_elapsed = time.time() - dynamic_http_start
                if aig_response.status_code == 200:
                    copy_start = time.time()
                    new_ad = aig_response.content
                    response_copy_elapsed = time.time() - copy_start
                    response_size_kb = len(aig_response.content) / 1024.0
                    recvd_img = True
            
            elapsed_time = time.time() - total_start_time
            
            if recvd_img and not dummy_ad:
                if data_available_predefined:
                    time_taken = f"Pre-defined ad fetched in {predefined_http_elapsed:.2f} seconds"
                else:
                    time_taken = f"Dynamic ad generated in {dynamic_http_elapsed:.2f} seconds "
                # Image and trace must become visible together, or a client can pair the new JPEG
                # with the previous ad's id and ready time.
                with self._state_lock:
                    self.ad_sequence += 1
                    ready_ns = time.time_ns()
                    trace = {
                        'ad_id': self.ad_sequence,
                        'ready_ns': ready_ns,
                        'path': 'predefined' if data_available_predefined else 'dynamic',
                        'ase_query_ms': predefined_http_elapsed * 1000 if check_predefined else None,
                        'aig_generation_ms': None if data_available_predefined else dynamic_http_elapsed * 1000,
                        'ad_generation_total_ms': elapsed_time * 1000,
                        'response_size_kb': len(new_ad) / 1024,
                    }
                    if publish:
                        self.last_generated_ad = new_ad
                        self.ad_ready_ns = ready_ns
                        self.time_taken_last_generated_ad = time_taken
                        self.list_of_clients = []  # Reset client list to force refresh
                        self.last_ad_trace = trace
                        if camera_event:
                            self.pending_display_events['camera'] = (label, trace, 'camera')
                result = (new_ad, trace, time_taken)
                logger.info(f"Advertisement generated successfully for product: {label} (took {elapsed_time:.2f} seconds)")
                logger.info(time_taken)
            else:
                if publish:
                    with self._state_lock:
                        self.last_generated_ad = None
                if not dummy_ad: 
                    logger.error(f"AIG server error: {aig_response.status_code} (took {elapsed_time:.2f} seconds)")

        except Exception as e:
            logger.error(f"Error processing message: {str(e)}")
        return result
        
    def get_current_advertisement(self, height=None, width=None, client_id=None):
        """Return the current advertisement being displayed, optionally resized"""
        # Update last known dimensions
        if height:
            self.last_known_height = height
        if width:
            self.last_known_width = width

        # Agent-commanded override takes priority; served continuously until expiry
        with self._state_lock:
            override_ad, override_item = self.agent_override_ad, self.agent_override_item
            live = bool(override_ad) and time.time() < self.agent_override_until
            pending = self._take_display_event('agent') if live else None
        if live:
            self._override_shown = True
            if pending:
                emit_image_ad_displayed(*pending)
            return override_ad, f"Agent-commanded: {override_item}", None, None
        if self._override_shown or self._video_shown:
            # Browsers keep the last image on a 204, so every client must receive the camera ad again.
            self._override_shown = False
            self._video_shown = False
            with self._state_lock:
                self.list_of_clients = []

        # Return None if no ad has been generated yet
        if client_id is None:
            return None, 0, None, None
        with self._state_lock:
            # Client already received this ad
            if self.last_generated_ad is None or client_id in self.list_of_clients:
                return None, 0, None, None
            self.list_of_clients.append(client_id)
            ad_data = self.last_generated_ad
            time_taken = self.time_taken_last_generated_ad
            ready_ns = self.ad_ready_ns
            # The trace id, not ad_sequence: an agent ad generated meanwhile advanced the sequence.
            ad_id = self.last_ad_trace['ad_id'] if ready_ns is not None and self.last_ad_trace else None
            pending = self._take_display_event('camera', ad_id) if ad_id is not None else None
        delivery_id = uuid.uuid4().hex if BENCHMARK_MODE and ad_id is not None else None
        if pending:
            emit_image_ad_displayed(*pending)
        if BENCHMARK_MODE and ad_id is not None:
            logger.info("WEB_UI_AD_SERVED %s", json.dumps({
                'ad_id': ad_id,
                'delivery_id': delivery_id,
                'ready_to_served_ms': (time.time_ns() - ready_ns) / 1_000_000,
            }))
        return ad_data, time_taken, ad_id, delivery_id
    
    def generate_video_ad(self, label, associations, description_override=None):
        """Return (bytes, mimetype, generation_label) for label: a provisioned predefined video if one
        exists, otherwise a single AIG Text2VideoPipeline (LTX-Video) call producing genuinely
        temporally-related frames, already encoded server-side into an animated WEBP (image/webp) that
        loops continuously. generation_label is a short human-readable string (predefined vs. dynamic,
        with elapsed time) shown in the UI once the ad is actually displayed. The ad stays live on
        screen for the fixed VIDEO_AD_DISPLAY_SECONDS regardless of source. Returns (None, None, None)
        on failure. MCP-triggered only; never called from the camera-driven flow.

        label and description_override are mutually exclusive (enforced by the only caller,
        trigger_video_ad_core): when description_override is given, it is used verbatim as the AIG
        prompt (no style suffix appended, since a caller-supplied description is expected to be
        self-contained), with no overlays and no predefined-video lookup (there is no catalog item to
        look one up for) - a plain AIG generation from the description."""
        global product_video_paths

        if label:
            predefined = product_video_paths.get(label)
            if predefined:
                try:
                    logger.info(f"Using predefined video ad for product: {label}")
                    with open(predefined['path'], 'rb') as f:
                        return f.read(), predefined['mimetype'], "Pre-defined video ad fetched instantly"
                except Exception as e:
                    logger.error(f"Failed to read predefined video ad for '{label}': {str(e)}")
                    return None, None, None

        log_label = label or "custom description"
        start_time = time.time()
        try:
            if description_override:
                aig_payload = {"description": description_override}
                logger.info("Generating video from custom description.")
            else:
                logger.info(f"No predefined video ad for '{label}'; generating a fresh video via the AIG model.")
                aig_payload, description, _ = self._build_aig_payload(label, associations, style_suffix=VIDEO_AD_STYLE_SUFFIX)
                aig_payload["description"] = description
            # Text2VideoPipeline is only ever loaded on CPU/GPU; NPU (valid for the image model) falls back to GPU
            if AIG_VIDEO_INFERENCE_DEVICE in {"CPU", "GPU"}:
                video_device = AIG_VIDEO_INFERENCE_DEVICE
            else:
                logger.info(f"AIG_VIDEO_INFERENCE_DEVICE={AIG_VIDEO_INFERENCE_DEVICE} not supported for video generation; using GPU")
                video_device = "GPU"
            aig_payload["device"] = video_device
            # The seed controls generated video variation, not a security decision.
            aig_payload["seed"] = random.randint(0, 2**31 - 1)  # nosec B311

            try:
                aig_response = self.http_session.post(
                    AIG_DYNAMIC_VIDEO_AD_ENDPOINT,
                    headers={
                        'accept': 'application/json',
                        'Content-Type': 'application/json'
                    },
                    json=aig_payload,
                    timeout=900
                )
            except Exception as e:
                logger.error(f"Failed to reach AIG server while generating video ad for '{log_label}': {str(e)}")
                return None, None, None

            if aig_response.status_code != 200:
                logger.error(f"AIG server error while generating video ad for '{log_label}': {aig_response.status_code}")
                return None, None, None

            elapsed = time.time() - start_time
            return aig_response.content, 'image/webp', f"Video ad dynamically generated in {elapsed:.2f} seconds"
        except Exception as e:
            logger.error(f"Unexpected error generating video ad for '{log_label}': {str(e)}")
            return None, None, None

    def get_current_video_ad(self, client_id=None):
        """Return (bytes, mimetype, generation_label) once per client while the video override window is live."""
        if not (self.video_override_media and time.time() < self.video_override_until):
            return None
        if client_id is None:
            return None
        self._video_shown = True
        if client_id not in self.video_list_of_clients:
            self.video_list_of_clients.append(client_id)
            return self.video_override_media
        return None

    def is_video_ad_active(self):
        """True while a video override is live, regardless of per-client delivery state."""
        return bool(self.video_override_media) and time.time() < self.video_override_until

    def stop(self):
        """Stop the processor thread"""
        self.running = False
        self.http_session.close()
        logger.info("Ad_Generator thread stopping")

# Global message processor instance
ad_generator_Obj = Ad_Generator()

class MQTTSubscriber:
    """MQTT Subscriber Client for Digital Signage"""
    
    def __init__(self, broker, port, topic):
        self.broker = broker
        self.port = port
        self.topic = topic
        self.client = mqtt.Client()
        self.connected = False
   
        
        # Set up callbacks
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message

        self.list_of_processed_products = []
        self.last_processed_item = ""
        self.last_n_messages_labels = []  # Track labels from last N messages
        self.object_recency_count = int(os.getenv('OBJECT_RECENCY_FRAME_COUNT', 5))
        self.object_threshold_confidence = float(os.getenv('OBJECT_CONFIDENCE_THRESHOLD', 0.5))
        self.max_message_history = self.object_recency_count * 2  # Number of messages to track
        self.last_detection_seen = {}  # label -> monotonic time it last passed the detection checks

        logger.info(f"MQTT Subscriber initialized for {broker}:{port} on topic {topic}")
    
    def on_connect(self, client, userdata, flags, rc):
        """Callback when connected to MQTT broker"""
        if rc == 0:
            self.connected = True
            logger.info(f"Connected to MQTT broker at {self.broker}:{self.port}")
            # Subscribe to topic
            client.subscribe(self.topic)
            logger.info(f"Subscribed to topic: {self.topic}")
        else:
            self.connected = False
            logger.error(f"Failed to connect to MQTT broker. Return code: {rc}")
    
    def on_disconnect(self, client, userdata, rc):
        """Callback when disconnected from MQTT broker"""
        self.connected = False
        if rc != 0:
            logger.warning(f"Unexpected disconnection from MQTT broker. Return code: {rc}")
        else:
            logger.info("Disconnected from MQTT broker")
    
    def on_message(self, client, userdata, msg):
        """Callback when a message is received"""
        arrival_ns = time.time_ns()
        selection_start = time.perf_counter_ns()
        stages = {}
        frame_id = None
        frame_time_ns = None
        try:
            topic = msg.topic
            payload = msg.payload.decode('utf-8')
            
            # Try to parse as JSON
            try:
                global message_queue
                message_data = json.loads(payload)
                frame_id = message_data.get('metadata', {}).get('frame_id')
                frame_time_ns = message_data.get('metadata', {}).get('time')
                if (isinstance(frame_time_ns, int) and not isinstance(frame_time_ns, bool)
                        and 0 <= arrival_ns - frame_time_ns < 60_000_000_000):
                    stages['mqtt_to_web_ui_ms'] = (arrival_ns - frame_time_ns) / 1_000_000
                else:
                    frame_time_ns = None
                
                # Extract unique labels with confidence from current message
                stage_start = time.perf_counter_ns()
                current_message_labels = {}  # {label: [confidence1, confidence2, ...]}
                if 'metadata' in message_data and 'gva_meta' in message_data['metadata'] and len(message_data['metadata']['gva_meta']) > 0:
                    for i in range(len(message_data['metadata']['gva_meta'])):
                        if 'tensor' not in message_data['metadata']['gva_meta'][i]:
                            logger.info("No tensor data found in gva_meta")
                            continue
                        else:
                            tensors = message_data['metadata']['gva_meta'][i]['tensor']
                            for j in range(len(tensors)):
                                tensor = tensors[j]
                                confidence = tensor.get('confidence', None)
                                raw_label = tensor.get('label', 'unknown')
                                label = raw_label.strip().lower() if isinstance(raw_label, str) else 'unknown'
                                if confidence is not None and label != 'unknown':
                                    if label not in current_message_labels:
                                        current_message_labels[label] = []
                                    current_message_labels[label].append(confidence)
                    stages['label_normalization_ms'] = (time.perf_counter_ns() - stage_start) / 1_000_000
                    
                    # logger.info(f"Unique labels detected in current message: {current_message_labels.keys()}")
                    
                    # Update message history first - add current labels and maintain size
                    stage_start = time.perf_counter_ns()
                    self.last_n_messages_labels.append(current_message_labels)
                    if len(self.last_n_messages_labels) > self.max_message_history:
                        self.last_n_messages_labels.pop(0)
                    
                    # Count occurrences and track confidence scores for each label in last N messages
                    label_data = {}  # {label: {'count': X, 'confidences': [...]}}
                    for labels_dict in self.last_n_messages_labels:
                        for label, confidences in labels_dict.items():
                            if label not in label_data:
                                label_data[label] = {'count': 0, 'confidences': []}
                            label_data[label]['count'] += 1
                            label_data[label]['confidences'].extend(confidences)
                    recency_eligible = [(label, data) for label, data in label_data.items()
                                        if data['count'] >= self.object_recency_count]
                    stages['recency_filtering_ms'] = (time.perf_counter_ns() - stage_start) / 1_000_000

                    # Process labels that appear in at least N of the last X messages
                    # and haven't been processed recently
                    stage_start = time.perf_counter_ns()
                    label_to_process = []
                    label_confidence = {}
                    for label, data in recency_eligible:
                        avg_confidence = sum(data['confidences']) / len(data['confidences'])
                        # logger.info(f"Label '{label}' detected in {data['count']}/{len(self.last_n_messages_labels)} recent messages, avg confidence: {avg_confidence:.3f}")
                        if avg_confidence >= self.object_threshold_confidence:  # Confidence threshold
                            label_to_process.append(label)
                            label_confidence[label] = avg_confidence
                    stages['confidence_gating_ms'] = (time.perf_counter_ns() - stage_start) / 1_000_000
                    if len(label_to_process) > 0:
                        logger.debug(f"Labels to process after recency check: {label_to_process}")
                        message_queue.put(SelectionCandidates(label_to_process, frame_id, frame_time_ns))
                        self.emit_detection_events(label_confidence)
                    
                else:
                    logger.info("No tensor data found in gva_meta")
                    self.last_n_messages_labels.clear()  # Clear history if no data
                    self.list_of_processed_products.clear()  # Clear processed products list
                    self.last_processed_item = ""  # Reset last processed item

                
            except json.JSONDecodeError:
                message_data = {'raw': payload}                    
        except Exception as e:
            logger.error(f"Error processing MQTT message: {str(e)}")
        finally:
            if BENCHMARK_MODE and frame_id is not None:
                stages['callback_total_ms'] = (time.perf_counter_ns() - selection_start) / 1_000_000
                logger.info("WEB_UI_SELECTION %s", json.dumps({
                    'frame_id': frame_id,
                    'recency_frames': self.object_recency_count,
                    'confidence_threshold': self.object_threshold_confidence,
                    **stages,
                }))
    
    def emit_detection_events(self, label_confidence):
        """Emit product_detected when a label appears, or reappears after being absent for the cooldown."""
        now = time.monotonic()
        for label, confidence in label_confidence.items():
            last_seen = self.last_detection_seen.get(label)
            self.last_detection_seen[label] = now
            if last_seen is None or now - last_seen >= DETECTION_EVENT_COOLDOWN_SECONDS:
                events.emit(events.PRODUCT_DETECTED, label=label, confidence=round(confidence, 3))

    def connect(self):
        """Connect to MQTT broker"""
        try:
            self.client.connect(self.broker, self.port, 60)
            self.client.loop_start()
            logger.info(f"MQTT client loop started for {self.broker}:{self.port}")
        except Exception as e:
            logger.error(f"Failed to connect to MQTT broker: {str(e)}")
            raise
    
    def disconnect(self):
        """Disconnect from MQTT broker"""
        try:
            self.client.loop_stop()
            self.client.disconnect()
            logger.info("MQTT client disconnected")
        except Exception as e:
            logger.error(f"Error disconnecting MQTT client: {str(e)}")

# Global MQTT subscriber instance
mqtt_subscriber = None

# Configuration
@app.route('/')
def index():
    """Main page with video stream displayed on the left"""
    return render_template('index.html', benchmark_mode=BENCHMARK_MODE)

@app.route('/portrait')
def portrait():
    """Portrait mode page"""
    return render_template('portrait.html', benchmark_mode=BENCHMARK_MODE)

@app.route('/get_current_advertisement', methods=['GET'])
def get_current_advertisement():
    """Get current advertisement with optional width and height parameters"""
    global ad_generator_Obj
    
    # Get width and height from query parameters
    width = request.args.get('width', type=int)
    height = request.args.get('height', type=int)
    client_id = request.args.get('client_id', type=str)

    # Video override takes priority over the image flow; served once per client, then 204 until
    # the window expires, so the frontend never falls back to an image mid-clip. While a video is
    # still generating in the background, this intentionally falls through to the image flow below
    # so the existing camera-driven display keeps updating normally instead of freezing.
    video_result = ad_generator_Obj.get_current_video_ad(client_id)
    if video_result:
        video_data, mimetype, gen_label = video_result
        extension = {'video/mp4': 'mp4', 'image/webp': 'webp', 'image/gif': 'gif'}.get(mimetype, 'bin')
        return Response(
            video_data,
            mimetype=mimetype,
            headers={
                'Content-Disposition': f'inline; filename="current_ad.{extension}"',
                'X-Generation-Time': gen_label
            }
        )
    if ad_generator_Obj.is_video_ad_active():
        return jsonify({'status': 'ok'}), 204

    ad_data, time_taken, ad_id, delivery_id = ad_generator_Obj.get_current_advertisement(height, width, client_id)

    if ad_data:
        headers = {
            'Content-Disposition': 'inline; filename="current_ad.jpg"',
            'X-Generation-Time': time_taken
        }
        if ad_id is not None:
            headers['X-Ad-Id'] = str(ad_id)
        if delivery_id is not None:
            headers['X-Delivery-Id'] = delivery_id
        return Response(ad_data, mimetype='image/jpeg', headers=headers)
    else:   
        return jsonify({'status': 'ok'}), 204


@app.route('/ad_rendered', methods=['POST'])
def ad_rendered():
    """Record browser-reported ad fetch and render timing for benchmarking."""
    if not BENCHMARK_MODE:
        return jsonify({'error': 'benchmark mode disabled'}), 404
    data = request.get_json(silent=True) or {}
    try:
        record = {'ad_id': int(data['ad_id'])}
        record['delivery_id'] = uuid.UUID(str(data['delivery_id'])).hex
        for key in ('browser_fetch_ms', 'browser_render_ms'):
            value = float(data[key])
            if not 0 <= value < 600000:
                raise ValueError(key)
            record[key] = value
    except (KeyError, TypeError, ValueError):
        return jsonify({'error': 'invalid timing'}), 400
    logger.info("WEB_UI_AD_RENDERED %s", json.dumps(record))
    return '', 204


def normalize_display_seconds(value, default=60):
    """Coerce a display_seconds input to a positive int; falls back to default on non-numeric or non-positive values."""
    try:
        value = int(value)
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def acquire_generation_lock_for_agent(lock):
    """Acquire the image _generation_lock on behalf of an agent call (trigger_ad/select_dynamic_ad),
    retrying for up to AGENT_LOCK_WAIT_SECONDS instead of a single non-blocking attempt. While waiting,
    signals the camera loop (via agent_wants_generation_lock()) to skip its own turn rather than racing
    for the lock, since the camera loop can otherwise hold/reacquire it almost continuously. Returns
    True once acquired, False if the window elapses first (caller must not call lock.release() in that
    case - nothing was acquired)."""
    global ad_generator_Obj
    ad_generator_Obj._signal_agent_wants_lock()
    try:
        deadline = time.time() + AGENT_LOCK_WAIT_SECONDS
        while True:
            if lock.acquire(blocking=False):
                return True
            remaining = deadline - time.time()
            if remaining <= 0:
                return False
            time.sleep(min(0.1, remaining))
    finally:
        ad_generator_Obj._clear_agent_wants_lock()


def trigger_ad_core(item, display_seconds=60, promo_text=None, slogan=None):
    """Resolve a raw item name and display its ad. Shared by the REST route and the MCP trigger_ad tool."""
    global ad_generator_Obj, product_associations

    resolved = resolve_product_label(item)
    if not resolved or resolved not in product_associations:
        return {'error': f'Unknown item: {item}', 'available_items': sorted(product_associations.keys())}

    display_seconds = normalize_display_seconds(display_seconds)
    associations = [dict(a) for a in product_associations[resolved]]
    # Applied to every variant, not just index 0, since generate_advertisement may pick any variant index
    if promo_text:
        for a in associations:
            a['promo_details'] = promo_text
    if slogan:
        for a in associations:
            a['slogan'] = slogan

    # Held across the acquire check and the background thread's generation so nothing can
    # steal the lock in between (acquire-then-release-then-reacquire would race the camera thread).
    if not acquire_generation_lock_for_agent(ad_generator_Obj._generation_lock):
        return {'error': 'Another ad generation is already in progress; try again in a few seconds.'}

    def _generate_and_set(item_name, assocs, secs):
        ad_generator_Obj.agent_override_generating = True
        ad_generator_Obj.agent_override_item = item_name
        ad_generator_Obj.agent_override_cancelled = False
        my_epoch = ad_generator_Obj.override_epoch
        try:
            captured, trace, _ = ad_generator_Obj.generate_agent_advertisement(item_name, assocs)
            if not captured:
                if ad_generator_Obj.override_epoch == my_epoch:
                    logger.error(f"Agent ad generation produced no image for '{item_name}'")
                    ad_generator_Obj.agent_override_item = None
            elif ad_generator_Obj.set_agent_override(captured, secs, item_name, trace, my_epoch):
                logger.info(f"Agent ad ready for '{item_name}' ({secs}s)")
            else:
                logger.info(f"Agent ad for '{item_name}' discarded; override was cleared or superseded during generation")
        finally:
            ad_generator_Obj.agent_override_generating = False
            ad_generator_Obj._generation_lock.release()

    try:
        threading.Thread(target=_generate_and_set, args=(resolved, associations, display_seconds), daemon=True).start()
    except RuntimeError:
        ad_generator_Obj._generation_lock.release()
        return {'error': 'Failed to start ad generation; try again in a few seconds.'}
    logger.info(f"Agent ad generation started for '{resolved}' ({display_seconds}s), returning immediately")
    return {
        'status': 'generating',
        'item': resolved,
        'display_seconds': display_seconds,
        'message': f"Ad for '{resolved}' is being generated and will appear on the display shortly. Use get_active_ad to check when it is live."
    }


def trigger_video_ad_core(item=None, description=None, display_seconds=None):
    """Resolve exactly one of a catalog item or a free-text description, then display a video ad, live
    on screen for display_seconds (default VIDEO_AD_DISPLAY_SECONDS), looping continuously. MCP-only
    (trigger_video_ad tool); never called from the camera-driven flow. Exactly one of item/description is
    required - not both, since combining them would apply one item's price/promo/slogan/frame overlays
    over unrelated AI-generated content described by the other.

    - item only: predefined video if provisioned for the item, else AI-generated using the catalog's
      dynamic_ad_prompt and price/promo/slogan/frame overlays.
    - description only: AI-generated directly from the given text, no overlays, no predefined-video
      lookup (there is no catalog item to look one up for).

    Rejected (with remaining seconds) if a video ad is still actively displaying, and separately
    rejected if a video ad is still being generated - both require the caller to retry later rather
    than preempting/queuing, so a fast follow-up call can never cut short a video still on screen.
    """
    global ad_generator_Obj, product_associations

    item = (item or '').strip()
    description = (description or '').strip()
    item_given = not _is_blank(item)
    description_given = not _is_blank(description)
    if not item_given and not description_given:
        return {'error': 'Provide either item or description.'}
    if item_given and description_given:
        return {'error': 'Provide only one of item or description, not both.'}
    display_seconds = normalize_display_seconds(display_seconds, default=VIDEO_AD_DISPLAY_SECONDS)

    resolved = None
    associations = None
    if item_given:
        resolved = resolve_product_label(item)
        if not resolved or resolved not in product_associations:
            return {'error': f'Unknown item: {item}', 'available_items': sorted(product_associations.keys())}
        associations = [dict(a) for a in product_associations[resolved]]

    # Label shown in status/logs when there's no catalog item to name the ad after.
    display_label = resolved or (description[:60] + ('...' if len(description) > 60 else ''))

    if ad_generator_Obj.is_video_ad_active():
        remaining = max(0.0, ad_generator_Obj.video_override_until - time.time())
        return {'error': f"A video ad for '{ad_generator_Obj.video_override_item}' is still playing, "
                          f"{remaining:.1f}s remaining; try again once it finishes."}

    if not ad_generator_Obj._video_generation_lock.acquire(blocking=False):
        return {'error': 'Another video ad generation is already in progress; try again in a few seconds.'}

    def _generate_and_set(label, assocs, desc_override, status_label, secs):
        ad_generator_Obj.video_override_generating = True
        ad_generator_Obj.video_override_item = status_label
        ad_generator_Obj.video_override_cancelled = False
        my_epoch = ad_generator_Obj.video_override_epoch
        try:
            video_bytes, mimetype, gen_label = ad_generator_Obj.generate_video_ad(label, assocs, description_override=desc_override or None)  # exactly one of label/desc_override is set
            if ad_generator_Obj.video_override_epoch != my_epoch:
                logger.info(f"Video ad for '{status_label}' discarded; override was cleared during generation")
            elif video_bytes:
                with ad_generator_Obj._state_lock:
                    # A newer video command supersedes a running image ad, which must not resume after it,
                    # and an image request still generating, which must not appear after the video.
                    ad_generator_Obj.override_epoch += 1
                    ad_generator_Obj.agent_override_ad = None
                    ad_generator_Obj.agent_override_until = 0.0
                    ad_generator_Obj.pending_display_events['agent'] = None
                    if ad_generator_Obj.agent_override_generating:
                        ad_generator_Obj.agent_override_cancelled = True
                    else:
                        ad_generator_Obj.agent_override_item = None
                ad_generator_Obj.video_override_until = time.time() + secs
                ad_generator_Obj.video_list_of_clients = []  # reset so every polling client gets it once
                # Banner mirrors the image-ad convention ("Agent-commanded: <item>") instead of the raw
                # generation-time string, since trigger_video_ad is always agent-commanded (never camera-driven).
                ad_generator_Obj.video_override_media = (video_bytes, mimetype, f"Agent-commanded: {status_label}")  # set last: single atomic swap
                logger.info(f"Video ad ready for '{status_label}' ({secs}s, {mimetype}, {gen_label})")
                events.emit(events.AD_DISPLAYED, product=status_label,
                            variant='predefined' if gen_label.startswith('Pre-defined') else 'generated',
                            media='video', trigger='agent')
            else:
                logger.error(f"Video ad generation produced no clip for '{status_label}'")
                ad_generator_Obj.video_override_item = None
        finally:
            ad_generator_Obj.video_override_generating = False
            ad_generator_Obj._video_generation_lock.release()

    try:
        threading.Thread(target=_generate_and_set, args=(resolved, associations, description, display_label, display_seconds), daemon=True).start()
    except RuntimeError:
        ad_generator_Obj._video_generation_lock.release()
        return {'error': 'Failed to start video ad generation; try again in a few seconds.'}
    logger.info(f"Video ad generation started for '{display_label}' ({display_seconds}s), returning immediately")
    return {
        'status': 'generating',
        'item': display_label,
        'display_seconds': display_seconds,
        'message': f"Video ad for '{display_label}' is being generated and will appear on the display once ready, looping for {display_seconds}s. This can take a few minutes."
    }


def clear_agent_override():
    """Clear any agent-commanded overrides (image and video) and return to the camera-driven ad flow.
    Used by the MCP clear_ad tool. Clears both unconditionally rather than first checking which one is
    active/generating - resetting state that was already idle is a harmless no-op, and bumping both
    epochs also invalidates any in-flight generation (image or video) so its result is discarded on
    completion instead of appearing after the clear.

    The item fields are only nulled out when their generation isn't currently in flight - otherwise
    get_current_ad's '..._generating' status would report an item name of 'None' until that thread's
    own finally block flips '..._generating' back to False (at which point the now-stale item name is
    no longer read by get_active_ad_info() anyway, since neither of its mode checks match). When a
    generation is in flight, its '..._cancelled' flag is set instead so get_active_ad_info() can report
    that the in-progress request was abandoned, rather than implying it will still appear - the
    generation lock itself isn't released early (the underlying AIG call can't be aborted), so a new
    trigger may still be rejected as busy until that abandoned request completes on its own."""
    global ad_generator_Obj
    prev_item = ad_generator_Obj.agent_override_item
    with ad_generator_Obj._state_lock:
        ad_generator_Obj.agent_override_ad = None
        ad_generator_Obj.agent_override_until = 0.0
        ad_generator_Obj.pending_display_events['agent'] = None
        ad_generator_Obj.override_epoch += 1  # invalidates any image generation started before this clear
    if ad_generator_Obj.agent_override_generating:
        ad_generator_Obj.agent_override_cancelled = True
    else:
        ad_generator_Obj.agent_override_item = None

    prev_video_item = ad_generator_Obj.video_override_item
    ad_generator_Obj.video_override_media = None
    ad_generator_Obj.video_override_until = 0.0
    if ad_generator_Obj.video_override_generating:
        ad_generator_Obj.video_override_cancelled = True
    else:
        ad_generator_Obj.video_override_item = None
    ad_generator_Obj.video_override_epoch += 1  # invalidates any video generation started before this clear

    logger.info(f"Agent cleared override ad (image: {prev_item}, video: {prev_video_item})")
    return {'status': 'ok', 'cleared_item': prev_item, 'cleared_video_item': prev_video_item}


def get_active_ad_info():
    """Build the current display status as a dict; used by the get_current_ad MCP tool."""
    global ad_generator_Obj
    now = time.time()
    if ad_generator_Obj.video_override_generating:
        mode = 'video_cancelling' if ad_generator_Obj.video_override_cancelled else 'video_generating'
        return {'mode': mode, 'item': ad_generator_Obj.video_override_item, 'seconds_remaining': None}
    if ad_generator_Obj.video_override_media and now < ad_generator_Obj.video_override_until:
        return {'mode': 'video', 'item': ad_generator_Obj.video_override_item,
                'seconds_remaining': round(ad_generator_Obj.video_override_until - now, 1)}
    if ad_generator_Obj.agent_override_generating:
        mode = 'agent_cancelling' if ad_generator_Obj.agent_override_cancelled else 'generating'
        return {'mode': mode, 'item': ad_generator_Obj.agent_override_item, 'seconds_remaining': None}
    if ad_generator_Obj.agent_override_ad and now < ad_generator_Obj.agent_override_until:
        return {'mode': 'agent', 'item': ad_generator_Obj.agent_override_item,
                'seconds_remaining': round(ad_generator_Obj.agent_override_until - now, 1)}
    return {'mode': 'camera', 'item': ad_generator_Obj.last_selected_item, 'seconds_remaining': None}


def load_context_rules(path):
    """Load context-to-product resolution rules used by select_dynamic_ad. Missing/invalid file disables the feature."""
    global context_rules
    try:
        with open(path, 'r') as f:
            context_rules = json.load(f)
        logger.info(f"Loaded {len(context_rules.get('rules', []))} context rules from {path}")
    except Exception as e:
        logger.warning(f"Could not load context rules from {path}: {str(e)}. select_dynamic_ad will be unavailable.")
        context_rules = {}


def _normalize_context_value(value):
    """Trim and lowercase a context value so e.g. 'Rain' / ' rain ' match the rules file's 'rain'."""
    return str(value).strip().lower() if value is not None else None


def resolve_context_to_product(context):
    """Match a context dict against context_rules; the rule matching the most fields wins. Matching is
    case/whitespace-insensitive but still requires an exact value match otherwise (no fuzzy/synonym matching)."""
    normalized_context = {k: _normalize_context_value(v) for k, v in context.items()}
    best_rule, best_score = None, -1
    for rule in context_rules.get('rules', []):
        score, matched = 0, True
        for key in ('weather', 'demand', 'age_mix', 'daypart'):
            rule_val = rule.get(key)
            if rule_val is None:
                continue
            if normalized_context.get(key) != _normalize_context_value(rule_val):
                matched = False
                break
            score += 1
        if matched and score > best_score:
            best_rule, best_score = rule, score
    if best_rule:
        return best_rule.get('product'), best_rule
    default_product = context_rules.get('default_product')
    return (default_product, {'default': True}) if default_product else (None, None)


def select_dynamic_ad_core(context, display_seconds=60, benchmark=False):
    """Resolve a context dict to a product and display its ad. Shared by the REST route and the MCP tool."""
    global ad_generator_Obj, product_associations

    product, matched_rule = resolve_context_to_product(context)
    if not product:
        return {'error': 'no matching rule and no default_product configured'}

    resolved = resolve_product_label(product)
    if not resolved or resolved not in product_associations:
        return {'error': f"resolved product '{product}' is not in the catalog"}

    associations = [dict(a) for a in product_associations[resolved]]
    display_seconds = normalize_display_seconds(display_seconds)

    if benchmark:
        # Synchronous call: waiting its turn on the lock (rather than failing fast) is the expected
        # behavior here; signaling intent lets the camera loop yield instead of racing this call for it.
        ad_generator_Obj.agent_override_generating = True
        ad_generator_Obj.agent_override_item = resolved
        ad_generator_Obj.agent_override_cancelled = False
        my_epoch = ad_generator_Obj.override_epoch
        ad_generator_Obj._signal_agent_wants_lock()
        try:
            start = time.time()
            with ad_generator_Obj._generation_lock:
                captured, trace, time_taken = ad_generator_Obj.generate_agent_advertisement(resolved, associations)
            total_ms = round((time.time() - start) * 1000)
        finally:
            ad_generator_Obj._clear_agent_wants_lock()
            ad_generator_Obj.agent_override_generating = False
        if ad_generator_Obj.override_epoch != my_epoch:
            return {'error': f"benchmark ad for '{resolved}' discarded; override was cleared during generation"}
        if not captured:
            return {'error': f"ad generation failed for '{resolved}'"}
        if not ad_generator_Obj.set_agent_override(captured, display_seconds, resolved, trace, my_epoch):
            return {'error': f"benchmark ad for '{resolved}' discarded; override was cleared during generation"}
        source = 'predefined' if 'Pre-defined' in (time_taken or '') else 'aig'
        return {
            'resolved_product': resolved, 'matched_rule': matched_rule, 'source': source,
            'timing_ms': {'total': total_ms}, 'status': 'ok'
        }

    # Held across the acquire check and the background thread's generation so nothing can
    # steal the lock in between (acquire-then-release-then-reacquire would race the camera thread).
    if not acquire_generation_lock_for_agent(ad_generator_Obj._generation_lock):
        return {'error': 'Another ad generation is already in progress; try again in a few seconds.'}

    def _generate_and_set(item_name, assocs, secs):
        ad_generator_Obj.agent_override_generating = True
        ad_generator_Obj.agent_override_item = item_name
        ad_generator_Obj.agent_override_cancelled = False
        my_epoch = ad_generator_Obj.override_epoch
        try:
            captured, trace, _ = ad_generator_Obj.generate_agent_advertisement(item_name, assocs)
            if not captured:
                if ad_generator_Obj.override_epoch == my_epoch:
                    logger.error(f"Context-resolved ad generation produced no image for '{item_name}'")
                    ad_generator_Obj.agent_override_item = None
            elif ad_generator_Obj.set_agent_override(captured, secs, item_name, trace, my_epoch):
                logger.info(f"Context-resolved ad ready for '{item_name}' ({secs}s)")
            else:
                logger.info(f"Context-resolved ad for '{item_name}' discarded; override was cleared or superseded during generation")
        finally:
            ad_generator_Obj.agent_override_generating = False
            ad_generator_Obj._generation_lock.release()

    try:
        threading.Thread(target=_generate_and_set, args=(resolved, associations, display_seconds), daemon=True).start()
    except RuntimeError:
        ad_generator_Obj._generation_lock.release()
        return {'error': 'Failed to start ad generation; try again in a few seconds.'}
    return {'resolved_product': resolved, 'matched_rule': matched_rule, 'status': 'generating', 'display_seconds': display_seconds}


def get_catalog_summary(full=False):
    """Build a per-product catalog summary; used by the get_catalog MCP tool."""
    global product_associations
    summary = []
    for product, entries in product_associations.items():
        if not entries:
            continue
        base = entries[0]
        cross_sells = sorted({e['associated_cross_sell'] for e in entries if e.get('associated_cross_sell')})
        item = {'product': product, 'price': base.get('price'), 'unit': base.get('unit'), 'cross_sells': cross_sells}
        if full:
            item['variants'] = entries
        summary.append(item)
    return summary


# Initialize the application
def initialize_app():
    """Initialize the video streaming application"""
    global mqtt_subscriber, ad_generator_Obj
    
    logger.info("Initializing Digital Signage Web UI...")
    
    # Create templates directory if it doesn't exist
    templates_dir = os.path.join(os.path.dirname(__file__), 'templates')
    os.makedirs(templates_dir, exist_ok=True)
    
    # Load product associations CSV
    csv_path = "/app/ProductAssociations.csv"
    if os.path.exists(csv_path):
        load_product_associations(csv_path)
    else:
        logger.warning(f"Product associations CSV not found at {csv_path}")

    # Load context rules for select_dynamic_ad (MCP action); safe to be missing, feature just stays disabled
    context_rules_path = "/app/context_rules.json"
    if os.path.exists(context_rules_path):
        load_context_rules(context_rules_path)
    else:
        logger.warning(f"Context rules file not found at {context_rules_path}. select_dynamic_ad will be unavailable.")

    # Start message processor thread
    try:
        ad_generator_Obj.start()
        logger.info("Message processor thread started successfully")
    except Exception as e:
        logger.error(f"Failed to start message processor thread: {str(e)}")
    
    #Generating test advertisement to warm up AIG server
    logger.info("Warming up AIG server by generating a test advertisement...")
    ad_generator_Obj.generate_advertisement("test_product", None, dummy_ad=True)

    # Initialize MQTT subscriber
    try:
        mqtt_subscriber = MQTTSubscriber(MQTT_BROKER, MQTT_PORT, MQTT_TOPIC)
        mqtt_subscriber.connect()
        logger.info(f"MQTT subscriber started successfully on {MQTT_BROKER}:{MQTT_PORT}")
    except Exception as e:
        logger.warning(f"Failed to initialize MQTT subscriber: {str(e)}")
        logger.warning("Continuing without MQTT functionality")
        os._exit(1)
    

if __name__ == '__main__':
    try:
        logger.info("Digital Signage Web UI initialized successfully")

        # Run the Flask app
        logger.info("Starting Flask server on http://0.0.0.0:5000")
        # Start Flask in a separate thread
        flask_thread = threading.Thread(target=lambda: app.run(host='0.0.0.0', port=5000, debug=False, threaded=True, use_reloader=False)) # nosec B104
        flask_thread.daemon = True
        flask_thread.start()
        logger.info("Flask server started in separate thread")
    
        # Check if AIG server is up
        logger.info(f"Checking AIG server availability at {AIG_SERVER_URL}")
        while True:
            try:
                response = requests.get(f"{AIG_SERVER_URL}", timeout=2)
                if response.status_code == 200:
                    logger.info("AIG server is up and running")
                    break
                else:
                    logger.warning(f"AIG server responded with status code: {response.status_code}")
            except requests.exceptions.RequestException as e:
                logger.error(f"Failed to connect to AIG server: {str(e)}")
                logger.error("Waiting for AIG server to become available...")
        
            time.sleep(1)

        # Initialize the application
        initialize_app()

        # Start MCP server (agent-facing tools) in its own daemon thread; failures here are isolated
        try:
            from mcp_server import run_mcp_server
            mcp_thread = threading.Thread(target=run_mcp_server, daemon=True)
            mcp_thread.start()
            logger.info("MCP server thread started")
        except Exception as e:
            logger.error(f"Failed to start MCP server thread: {str(e)}")

        # Keep main thread alive
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            logger.info("Shutting down...")
        
    except KeyboardInterrupt:
        logger.info("Received shutdown signal")
    finally:
        # Clean up message processor thread
        if ad_generator_Obj:
            try:
                ad_generator_Obj.stop()
                logger.info("Message processor thread stopped")
            except Exception as e:
                logger.error(f"Error stopping message processor: {str(e)}")
        
        # Clean up MQTT subscriber
        if mqtt_subscriber:
            try:
                mqtt_subscriber.disconnect()
                logger.info("MQTT subscriber disconnected")
            except Exception as e:
                logger.error(f"Error disconnecting MQTT subscriber: {str(e)}")