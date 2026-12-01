import os
from src.utils.config import ConfigManager

env_manager = ConfigManager()
METADATA = env_manager.get("METADATA_REGISTRY")

def get_id(param: str) -> str:
    """The registry id of ``param``, or ``param`` if it is already an id.

    Tag lookup used Metadata, which the contract removed. A name that is not a
    registry id is not resolved here.
    """
    service_path = os.path.join(METADATA, param)
    if os.path.exists(service_path):
        return param
    return ""
