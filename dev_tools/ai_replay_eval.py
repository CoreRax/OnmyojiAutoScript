# This Python file uses the following encoding: utf-8
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2

from module.ai.agent import AIRecoveryAgent
from module.ai.types import AICandidateAction
from module.config.config import Config


def load_image(path: Path):
    image = cv2.imread(str(path))
    if image is None:
        return None
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def replay_unknown_page(agent: AIRecoveryAgent, metadata: dict, image):
    candidates = [
        AICandidateAction(key=item['key'], description=item.get('description', ''))
        for item in metadata.get('candidate_actions', [])
    ]
    return agent.analyze_unknown_page(
        image=image,
        task_name=metadata.get('task_name', ''),
        current_page=metadata.get('current_page'),
        known_pages=metadata.get('known_pages', []),
        candidate_actions=candidates,
    )


def replay_exception(agent: AIRecoveryAgent, metadata: dict, image):
    return agent.diagnose_exception(
        image=image,
        command=metadata.get('command', ''),
        exception_name=metadata.get('exception_name', ''),
        recent_actions=metadata.get('recent_actions', []),
    )


def evaluate_unknown_page_label(actual: dict, human_label: dict) -> tuple[bool | None, dict]:
    if not human_label.get('labeled'):
        return None, {}
    expected = {
        'action': human_label.get('action') or None,
        'candidate_key': human_label.get('candidate_key') or None,
    }
    matched = (
        actual.get('action') == expected['action']
        and actual.get('candidate_key') == expected['candidate_key']
    )
    return matched, expected


def evaluate_exception_label(actual: dict, human_label: dict) -> tuple[bool | None, dict]:
    if not human_label.get('labeled'):
        return None, {}
    expected = {
        'category': human_label.get('category') or None,
        'action': human_label.get('action') or None,
        'target_task': human_label.get('target_task') or None,
    }
    matched = (
        actual.get('category') == expected['category']
        and actual.get('action') == expected['action']
        and normalize_task(actual.get('target_task')) == normalize_task(expected['target_task'])
    )
    return matched, expected


def normalize_task(value):
    if value in ('', None):
        return None
    return str(value)


def main():
    parser = argparse.ArgumentParser(description='Replay recorded AI samples and generate an evaluation report')
    parser.add_argument('--config', default='template', help='Config name used to construct AIRecoveryAgent')
    parser.add_argument('--sample-root', default='./log/ai', help='Recorded sample root')
    parser.add_argument('--scene', choices=['unknown_page', 'exception_diagnosis', 'all'], default='all')
    parser.add_argument('--limit', type=int, default=0, help='Maximum number of samples to replay')
    parser.add_argument('--output', default='./log/ai/replay_report.json', help='Output JSON report path')
    parser.add_argument('--only-labeled', action='store_true', help='Only evaluate samples with human labels')
    args = parser.parse_args()

    config = Config(args.config)
    agent = AIRecoveryAgent(config)

    sample_root = Path(args.sample_root)
    samples = sorted([path for path in sample_root.iterdir() if path.is_dir()]) if sample_root.exists() else []
    if args.scene != 'all':
        samples = [path for path in samples if f'_{args.scene}_' in path.name]
    if args.limit > 0:
        samples = samples[:args.limit]

    report_items = []
    for sample_dir in samples:
        metadata_file = sample_dir / 'metadata.json'
        screenshot_file = sample_dir / 'screenshot.png'
        if not metadata_file.exists() or not screenshot_file.exists():
            continue
        metadata = json.loads(metadata_file.read_text(encoding='utf-8'))
        image = load_image(screenshot_file)
        if image is None:
            continue
        scene = metadata.get('scene', 'unknown')
        human_label = metadata.get('human_label', {})
        if scene == 'unknown_page':
            decision = replay_unknown_page(agent, metadata, image)
            actual = {
                'action': decision.action.value if decision else None,
                'candidate_key': decision.candidate_key if decision else None,
                'confidence': decision.confidence if decision else None,
            }
            expected = metadata.get('decision', {})
            matched_original = (
                actual['action'] == expected.get('action')
                and actual['candidate_key'] == expected.get('candidate_key')
            )
            matched_human, expected_human = evaluate_unknown_page_label(actual, human_label)
        elif scene == 'exception_diagnosis':
            decision = replay_exception(agent, metadata, image)
            actual = {
                'category': decision.category if decision else None,
                'action': decision.action.value if decision else None,
                'target_task': decision.target_task if decision else None,
                'confidence': decision.confidence if decision else None,
            }
            expected = metadata.get('decision', {})
            matched_original = (
                actual['category'] == expected.get('category')
                and actual['action'] == expected.get('action')
            )
            matched_human, expected_human = evaluate_exception_label(actual, human_label)
        else:
            continue
        if args.only_labeled and matched_human is None:
            continue
        report_items.append({
            'sample_dir': str(sample_dir),
            'scene': scene,
            'matched_original_decision': matched_original,
            'matched_human_label': matched_human,
            'expected': metadata.get('decision', {}),
            'expected_human_label': expected_human,
            'human_label': human_label,
            'actual': actual,
        })

    labeled_items = [item for item in report_items if item['matched_human_label'] is not None]
    summary = {
        'total': len(report_items),
        'matched_original_decision': sum(1 for item in report_items if item['matched_original_decision']),
        'labeled_total': len(labeled_items),
        'matched_human_label': sum(1 for item in labeled_items if item['matched_human_label']),
    }
    if summary['total']:
        summary['matched_original_rate'] = round(summary['matched_original_decision'] / summary['total'], 4)
    if summary['labeled_total']:
        summary['matched_human_rate'] = round(summary['matched_human_label'] / summary['labeled_total'], 4)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({'summary': summary, 'items': report_items}, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
