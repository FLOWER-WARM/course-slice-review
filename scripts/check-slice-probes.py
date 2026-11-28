"""Check saved local-model generations against a local factual rubric."""
import argparse
import json
import re
import unicodedata
from pathlib import Path


def normalized(value):
    return unicodedata.normalize('NFKC', value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rubric', type=Path, help='Local JSON array with example IDs and required/forbidden regexes')
    parser.add_argument('generations', nargs='+', type=Path)
    args = parser.parse_args()
    rubric = json.loads(args.rubric.read_text(encoding='utf-8-sig'))
    ids = {case['id'] for case in rubric}
    if not ids or len(ids) != len(rubric):
        parser.error('Rubric IDs must be non-empty and unique')
    all_passed = True
    for path in args.generations:
        records = json.loads(path.read_text(encoding='utf-8-sig'))
        by_id = {record['id']: record for record in records}
        if len(by_id) != len(records):
            parser.error(f'Duplicate generation IDs in {path.name}')
        cases = []
        for case in rubric:
            record = by_id.get(case['id'])
            failures = []
            if record is None:
                failures.append('missing')
            else:
                body = normalized(record['content'])
                if not body.strip():
                    failures.append('empty')
                if record.get('truncated') is not False:
                    failures.append('truncated or completion unknown')
                for pattern in case.get('required', []):
                    if not re.search(pattern, body):
                        failures.append(f'missing required pattern: {pattern}')
                for pattern in case.get('forbidden', []):
                    if re.search(pattern, body):
                        failures.append(f'forbidden pattern matched: {pattern}')
            cases.append({'id': case['id'], 'failures': failures})
        passed = sum(not case['failures'] for case in cases)
        all_passed = all_passed and passed == len(cases)
        print(json.dumps({'file': path.name, 'passed': passed, 'total': len(cases), 'cases': cases}, ensure_ascii=False))
    return 0 if all_passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
