from __future__ import annotations

import base64
import json
import re
from typing import Any

import cv2
import requests

from module.logger import logger


class OpenAICompatibleClient:
    def __init__(self, api_base: str, api_key: str, model: str, timeout_seconds: int, log_payload: bool = False):
        self.api_base = api_base.rstrip('/')
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.log_payload = log_payload

    def complete_json(self, *, system_prompt: str, user_prompt: str, images: list) -> dict[str, Any] | None:
        payload = {
            'model': self.model,
            'response_format': {'type': 'json_object'},
            'messages': [
                {'role': 'system', 'content': system_prompt},
                {'role': 'user', 'content': self._build_user_content(user_prompt=user_prompt, images=images)},
            ],
        }
        if self.log_payload:
            logger.info(f'AI request payload: {json.dumps(payload, ensure_ascii=False)[:2000]}')

        data = self._post(payload)
        content = data['choices'][0]['message']['content']
        if isinstance(content, list):
            content = ''.join(item.get('text', '') for item in content if isinstance(item, dict))
        return self._parse_json(content)

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        response = requests.post(
            f'{self.api_base}/chat/completions',
            headers={
                'Authorization': f'Bearer {self.api_key}',
                'Content-Type': 'application/json',
            },
            json=payload,
            timeout=self.timeout_seconds,
        )
        if response.status_code >= 400 and payload.get('response_format'):
            logger.info('AI provider rejected response_format, retry without it')
            payload = dict(payload)
            payload.pop('response_format', None)
            response = requests.post(
                f'{self.api_base}/chat/completions',
                headers={
                    'Authorization': f'Bearer {self.api_key}',
                    'Content-Type': 'application/json',
                },
                json=payload,
                timeout=self.timeout_seconds,
            )
        response.raise_for_status()
        return response.json()

    def _build_user_content(self, *, user_prompt: str, images: list) -> list[dict[str, Any]]:
        content: list[dict[str, Any]] = [{'type': 'text', 'text': user_prompt}]
        for image in images:
            encoded = self._encode_image(image)
            if not encoded:
                continue
            content.append({
                'type': 'image_url',
                'image_url': {'url': f'data:image/jpeg;base64,{encoded}'},
            })
        return content

    @staticmethod
    def _encode_image(image) -> str | None:
        ok, buffer = cv2.imencode('.jpg', cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
        if not ok:
            return None
        return base64.b64encode(buffer.tobytes()).decode('ascii')

    @staticmethod
    def _parse_json(content: str) -> dict[str, Any] | None:
        if not content:
            return None
        content = content.strip()
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            match = re.search(r'\{.*\}', content, re.S)
            if not match:
                return None
            return json.loads(match.group(0))
