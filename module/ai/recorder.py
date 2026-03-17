from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from module.base.utils import save_image
from module.logger import logger


class AISampleRecorder:
    def __init__(self, base_dir: str, enabled: bool = True):
        self.base_dir = Path(base_dir)
        self.enabled = enabled

    def record(self, *, scene: str, fingerprint: str, image, metadata: dict[str, Any]) -> str | None:
        if not self.enabled:
            return None
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        sample_dir = self.base_dir / f'{timestamp}_{scene}_{fingerprint[:8]}'
        os.makedirs(sample_dir, exist_ok=True)
        try:
            metadata = self._with_human_label(scene=scene, metadata=metadata)
            save_image(image, sample_dir / 'screenshot.png')
            with open(sample_dir / 'metadata.json', 'w', encoding='utf-8') as f:
                json.dump(metadata, f, ensure_ascii=False, indent=2, default=str)
            return str(sample_dir)
        except Exception as e:
            logger.warning(f'Failed to record AI sample: {e}')
            return None

    @staticmethod
    def _with_human_label(*, scene: str, metadata: dict[str, Any]) -> dict[str, Any]:
        data = dict(metadata)
        if 'human_label' in data:
            return data
        if scene == 'unknown_page':
            data['human_label'] = {
                'labeled': False,
                'action': '',
                'candidate_key': '',
                'notes': '',
            }
        elif scene == 'exception_diagnosis':
            data['human_label'] = {
                'labeled': False,
                'category': '',
                'action': '',
                'target_task': '',
                'notes': '',
            }
        else:
            data['human_label'] = {
                'labeled': False,
                'notes': '',
            }
        return data
