# Flask
from flask import Flask, g, request
# API
from server.apis import api
from server.apis.modelinf import model_lock
from database.version import Version_sch
# Dependencies
from database.version import AigServerMetadata
# Logging
from datetime import datetime
import logging
import os
import threading
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Keeps stage timing out of the normal serving path
BENCHMARK_MODE = os.getenv('BENCHMARK_MODE', 'false').strip().lower() == 'true'

class AigServer:

    def __init__(self):
        logger.info(f"Starting AIG Server version {AigServerMetadata.version()}")
        self.app = Flask(__name__) # Defining 
        logger.info(f"Flask App initialized")
        api.init_app(self.app) # Initializing APIs in App
        logger.info(f"API initialized")
        @self.app.after_request
        def add_search_timings(response):
            if BENCHMARK_MODE and request.headers.get('X-Benchmark-Timing', '').lower() == 'true':
                timings = getattr(g, 'benchmark_timings', None)
                if timings:
                    response.headers['Server-Timing'] = ', '.join(
                        f'{name};dur={duration:.3f}' for name, duration in timings.items()
                    )
            return response

    @staticmethod
    def _preload_video_model():
        if not AigServerMetadata.should_keep_model_in_memory():
            logger.warning("[AIG] AIG_PRELOAD_VIDEO_MODEL=true but AIG_KEEP_MODEL_IN_MEMORY is not true; "
                           "the preloaded model will be unloaded after the first video request")
        start = datetime.now()
        if AigServerMetadata().get_preloaded_video_model() is not None:
            logger.info(f"[AIG] Video model preloaded in {(datetime.now() - start).total_seconds():.1f}s")
        else:
            logger.warning("[AIG] Video model preload failed; it will be retried on the first video request")

    @staticmethod
    def _warm_up_image_pipeline():
        """Load the image model and run one small generation, so the first ad is not slowed by lazy loading
        and first-run kernel compilation."""
        if not AigServerMetadata.should_keep_model_in_memory():
            logger.warning("[AIG] AIG_PRELOAD_IMAGE_MODEL=true but AIG_KEEP_MODEL_IN_MEMORY is not true; "
                           "the model would be unloaded after the first ad, so warm-up is skipped")
            return
        start = datetime.now()
        try:
            pipe = AigServerMetadata().get_preloaded_model()
            if pipe is None:
                logger.warning("[AIG] Image model warm-up failed; it will be retried on the first ad request")
                return
            with model_lock:
                pipe.generate("warm-up", width=AigServerMetadata.get_img_width(), height=AigServerMetadata.get_img_height(),
                              num_inference_steps=1, guidance_scale=0.0, num_images_per_prompt=1)
            logger.info(f"[AIG] Image pipeline ready in {(datetime.now() - start).total_seconds():.1f}s")
        except Exception as e:
            logger.warning(f"[AIG] Image pipeline warm-up failed ({e}); it will be retried on the first ad request")

    def run(self, hostname : str = "0.0.0.0", pport : int = AigServerMetadata.get_rest_server_port()): # nosec B104
        AigServerMetadata()  # initialise the singleton before the preload threads use it
        if AigServerMetadata.should_preload_image_model():
            threading.Thread(target=AigServer._warm_up_image_pipeline, name="image-warmup", daemon=True).start()
        else:
            logger.info("[AIG] Image model warm-up skipped (AIG_PRELOAD_IMAGE_MODEL is disabled)")
        if AigServerMetadata.should_preload_video_model():
            # Background thread so the REST server (images, ASe) is available while the model loads
            threading.Thread(target=AigServer._preload_video_model, name="video-preload", daemon=True).start()
        # threaded=True so ASe (Qdrant) requests aren't blocked behind slow AIG image generation
        # Debug mode is never enabled from this runtime path.
        return self.app.run(host= hostname, port=pport, debug=False, threaded=True)
    