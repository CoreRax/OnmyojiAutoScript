# This Python file uses the following encoding: utf-8
# @author runhey
# github https://github.com/runhey
from enum import Enum

from pydantic import Field

from tasks.Component.config_base import ConfigBase


class AIProvider(str, Enum):
    OPENAI_COMPATIBLE = 'openai_compatible'


class AIConfig(ConfigBase):
    enable: bool = Field(default=False, description='enable_help')
    provider: AIProvider = Field(default=AIProvider.OPENAI_COMPATIBLE, description='provider_help')
    model: str = Field(default='', description='model_help')
    api_base: str = Field(default='https://api.openai.com/v1', description='api_base_help')
    api_key: str = Field(default='', description='api_key_help')
    timeout_seconds: int = Field(default=20, ge=3, le=120, description='timeout_seconds_help')
    max_retries: int = Field(default=1, ge=0, le=3, description='max_retries_help')
    min_confidence: float = Field(default=0.7, ge=0.0, le=1.0, description='min_confidence_help')
    screenshot_history: int = Field(default=1, ge=1, le=3, description='screenshot_history_help')
    unknown_page_enable: bool = Field(default=True, description='unknown_page_enable_help')
    exception_diagnosis_enable: bool = Field(default=True, description='exception_diagnosis_enable_help')
    dry_run: bool = Field(default=True, description='dry_run_help')
    log_payload: bool = Field(default=False, description='log_payload_help')
    record_samples: bool = Field(default=True, description='record_samples_help')
    sample_dir: str = Field(default='./log/ai', description='sample_dir_help')
