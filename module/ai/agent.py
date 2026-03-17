from __future__ import annotations

import hashlib
import os
from time import sleep

import cv2
import requests

from module.ai.client import OpenAICompatibleClient
from module.ai.recorder import AISampleRecorder
from module.ai.types import AICandidateAction, AIActionType, AIExceptionDecision, AIUnknownPageDecision
from module.config.utils import convert_to_underscore
from module.exception import RequestHumanTakeover
from module.logger import logger


class AIRecoveryAgent:
    UNKNOWN_PAGE_SYSTEM_PROMPT = (
        'You are a UI recovery agent for a game automation system. '
        'Choose exactly one safe action from the provided candidates. '
        'Return strict JSON only.'
    )
    EXCEPTION_SYSTEM_PROMPT = (
        'You are an exception diagnosis agent for a game automation system. '
        'Classify the failure and choose one constrained recovery action. '
        'Return strict JSON only.'
    )
    SUPPORTED_EXCEPTION_CATEGORIES = {
        'soul_overflow',
        'network_error',
        'maintenance_popup',
        'update_popup',
        'stuck_loading',
        'unexpected_reward_popup',
        'battle_interrupted',
        'unknown',
    }

    def __init__(self, config):
        self.config = config
        self.ai_config = config.global_game.ai
        self.api_key = self.ai_config.api_key or os.getenv('OAS_AI_API_KEY') or os.getenv('OPENAI_API_KEY', '')
        self.api_base = self.ai_config.api_base or os.getenv('OAS_AI_API_BASE') or 'https://api.openai.com/v1'
        self.client = None
        self._scene_fingerprints: set[tuple[str, str]] = set()
        self._warned_disabled = False
        self.recorder = AISampleRecorder(
            base_dir=self.ai_config.sample_dir,
            enabled=self.ai_config.record_samples,
        )
        if self.enabled:
            self.client = OpenAICompatibleClient(
                api_base=self.api_base,
                api_key=self.api_key,
                model=self.ai_config.model,
                timeout_seconds=self.ai_config.timeout_seconds,
                log_payload=self.ai_config.log_payload,
            )

    @property
    def enabled(self) -> bool:
        return bool(self.ai_config.enable and self.ai_config.model and self.api_key)

    def analyze_unknown_page(self, *, image, task_name: str, current_page: str | None,
                             known_pages: list[str], candidate_actions: list[AICandidateAction]) -> AIUnknownPageDecision | None:
        if not self._scene_enabled('unknown_page'):
            return None
        fingerprint = self._fingerprint(image, extra=task_name)
        if self._seen('unknown_page', fingerprint):
            return None
        prompt = self._build_unknown_page_prompt(
            task_name=task_name,
            current_page=current_page,
            known_pages=known_pages,
            candidate_actions=candidate_actions,
        )
        data = self._request_json(
            scene='unknown_page',
            system_prompt=self.UNKNOWN_PAGE_SYSTEM_PROMPT,
            user_prompt=prompt,
            images=[image],
        )
        if not data:
            return None
        try:
            action = AIActionType(data.get('action', AIActionType.NO_ACTION))
        except ValueError:
            logger.warning(f'AI unknown page action is invalid: {data}')
            return None
        confidence = self._confidence(data.get('confidence', 0.0))
        if confidence < self.ai_config.min_confidence:
            logger.info(f'AI unknown page confidence too low: {confidence:.2f}')
            return None
        candidate_key = data.get('candidate_key')
        if action == AIActionType.CLICK_CANDIDATE and candidate_key not in {item.key for item in candidate_actions}:
            logger.warning(f'AI candidate key is invalid: {candidate_key}')
            return None
        sample_dir = self.recorder.record(
            scene='unknown_page',
            fingerprint=fingerprint,
            image=image,
            metadata={
                'scene': 'unknown_page',
                'task_name': task_name,
                'current_page': current_page,
                'known_pages': known_pages,
                'candidate_actions': [{'key': item.key, 'description': item.description} for item in candidate_actions],
                'decision': data,
            },
        )
        decision = AIUnknownPageDecision(
            action=action,
            confidence=confidence,
            reason=str(data.get('reason', '')),
            candidate_key=candidate_key,
            fingerprint=fingerprint,
            raw=data,
        )
        if sample_dir:
            decision.raw['sample_dir'] = sample_dir
        logger.info(f'AI unknown page decision: action={decision.action} confidence={decision.confidence:.2f} reason={decision.reason}')
        return decision

    def execute_unknown_page(self, decision: AIUnknownPageDecision, runtime, candidate_map: dict[str, AICandidateAction]) -> bool:
        if self.ai_config.dry_run:
            logger.info(f'AI dry-run unknown page action skipped: {decision.action}')
            return False
        if decision.action == AIActionType.CLICK_CANDIDATE and decision.candidate_key in candidate_map:
            button = candidate_map[decision.candidate_key].button
            runtime.click(button)
            return True
        if decision.action == AIActionType.WAIT:
            sleep(1.0)
            return True
        if decision.action == AIActionType.REQUEST_HUMAN_TAKEOVER:
            raise RequestHumanTakeover('AI requested human takeover')
        return False

    def diagnose_exception(self, *, image, command: str, exception_name: str, recent_actions: list[str] | None = None) -> AIExceptionDecision | None:
        if not self._scene_enabled('exception_diagnosis'):
            return None
        fingerprint = self._fingerprint(image, extra=f'{command}:{exception_name}')
        if self._seen('exception_diagnosis', fingerprint):
            return None
        prompt = self._build_exception_prompt(command=command, exception_name=exception_name, recent_actions=recent_actions or [])
        data = self._request_json(
            scene='exception_diagnosis',
            system_prompt=self.EXCEPTION_SYSTEM_PROMPT,
            user_prompt=prompt,
            images=[image],
        )
        if not data:
            return None
        category = str(data.get('category', 'unknown'))
        if category not in self.SUPPORTED_EXCEPTION_CATEGORIES:
            logger.warning(f'AI exception category is invalid: {data}')
            return None
        try:
            action = AIActionType(data.get('action', AIActionType.NO_ACTION))
        except ValueError:
            logger.warning(f'AI exception action is invalid: {data}')
            return None
        confidence = self._confidence(data.get('confidence', 0.0))
        if confidence < self.ai_config.min_confidence:
            logger.info(f'AI exception confidence too low: {confidence:.2f}')
            return None
        target_task = data.get('target_task')
        if target_task:
            target_task = convert_to_underscore(str(target_task))
        sample_dir = self.recorder.record(
            scene='exception_diagnosis',
            fingerprint=fingerprint,
            image=image,
            metadata={
                'scene': 'exception_diagnosis',
                'command': command,
                'exception_name': exception_name,
                'recent_actions': recent_actions or [],
                'decision': data,
            },
        )
        decision = AIExceptionDecision(
            category=category,
            action=action,
            confidence=confidence,
            reason=str(data.get('reason', '')),
            target_task=target_task,
            fingerprint=fingerprint,
            raw=data,
        )
        if sample_dir:
            decision.raw['sample_dir'] = sample_dir
        logger.info(
            f'AI exception decision: category={decision.category} action={decision.action} '
            f'confidence={decision.confidence:.2f} reason={decision.reason}'
        )
        return decision

    def _scene_enabled(self, scene: str) -> bool:
        if not self.enabled:
            if not self._warned_disabled:
                logger.info('AI recovery agent disabled or missing model/api key')
                self._warned_disabled = True
            return False
        if scene == 'unknown_page':
            return self.ai_config.unknown_page_enable
        if scene == 'exception_diagnosis':
            return self.ai_config.exception_diagnosis_enable
        return False

    def _request_json(self, *, scene: str, system_prompt: str, user_prompt: str, images: list) -> dict | None:
        if not self.client:
            return None
        attempts = self.ai_config.max_retries + 1
        for attempt in range(1, attempts + 1):
            try:
                return self.client.complete_json(system_prompt=system_prompt, user_prompt=user_prompt, images=images)
            except (requests.RequestException, ValueError, KeyError) as e:
                logger.warning(f'AI {scene} request failed[{attempt}/{attempts}]: {e}')
        return None

    @staticmethod
    def _confidence(value) -> float:
        try:
            return max(0.0, min(1.0, float(value)))
        except (TypeError, ValueError):
            return 0.0

    def _build_unknown_page_prompt(self, *, task_name: str, current_page: str | None, known_pages: list[str],
                                   candidate_actions: list[AICandidateAction]) -> str:
        actions = '\n'.join(f'- {item.key}: {item.description}' for item in candidate_actions)
        return (
            'Current task: {task}\n'
            'Current detected page: {page}\n'
            'Known pages: {known_pages}\n'
            'Candidate actions:\n{actions}\n'
            'Return JSON: {{"action":"click_candidate|wait|request_human_takeover|no_action","candidate_key":"...",'
            '"confidence":0.0,"reason":"..."}}'
        ).format(
            task=task_name or 'unknown',
            page=current_page or 'unknown',
            known_pages=', '.join(known_pages[:40]),
            actions=actions,
        )

    def _build_exception_prompt(self, *, command: str, exception_name: str, recent_actions: list[str]) -> str:
        return (
            'Task: {task}\n'
            'Exception: {exc}\n'
            'Recent actions: {recent}\n'
            'Return JSON: {{"category":"soul_overflow|network_error|maintenance_popup|update_popup|stuck_loading|'
            'unexpected_reward_popup|battle_interrupted|unknown","action":"task_call|goto_main|restart_game|wait|'
            'request_human_takeover|no_action","target_task":"SoulsTidy or empty","confidence":0.0,"reason":"..."}}'
        ).format(
            task=command,
            exc=exception_name,
            recent=', '.join(recent_actions[-6:]) if recent_actions else 'none',
        )

    def _seen(self, scene: str, fingerprint: str) -> bool:
        key = (scene, fingerprint)
        if key in self._scene_fingerprints:
            logger.info(f'AI {scene} skipped duplicated fingerprint')
            return True
        self._scene_fingerprints.add(key)
        return False

    @staticmethod
    def _fingerprint(image, extra: str = '') -> str:
        ok, buffer = cv2.imencode('.jpg', cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
        if not ok:
            return hashlib.md5(extra.encode('utf-8')).hexdigest()
        digest = hashlib.md5(buffer.tobytes())
        digest.update(extra.encode('utf-8'))
        return digest.hexdigest()
