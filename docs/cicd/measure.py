#!/usr/bin/env python3
"""Measure GitHub Actions metadata; never infer cache state or missing durations."""
import argparse
import datetime as dt
import json
import pathlib


def seconds(start, end):
    if not start or not end:
        return None
    a, b = (dt.datetime.fromisoformat(s.replace('Z', '+00:00')) for s in (start, end))
    return (b-a).total_seconds() if b >= a else None


def measure(run, jobs):
    records = []
    for job in jobs:
        phases = []
        for step in job.get('steps', []):
            duration = seconds(step.get('started_at'), step.get('completed_at'))
            if duration is not None and step.get('conclusion') != 'skipped':
                phases.append({'step': step['name'], 'seconds': duration,
                               'conclusion': step.get('conclusion')})
        records.append({'job': job['name'], 'conclusion': job.get('conclusion'),
                        'queue_or_dependency_seconds': seconds(run.get('created_at'), job.get('started_at')),
                        'execution_seconds': seconds(job.get('started_at'), job.get('completed_at')),
                        'steps': phases})
    durations = [j['execution_seconds'] for j in records]
    return {'run_id': run['id'], 'sha': run.get('head_sha'), 'attempt': run.get('run_attempt'),
            'conclusion': run.get('conclusion'),
            'workflow_start_delay_seconds': seconds(run.get('created_at'), run.get('run_started_at')),
            'workflow_elapsed_seconds': seconds(run.get('created_at'), run.get('updated_at')) if run.get('status') == 'completed' else None,
            'runner_seconds': sum(durations) if durations and all(d is not None for d in durations) else None,
            'jobs': records,
            'limitations': 'Job delay includes dependencies; runner seconds are elapsed job time, not billed minutes. Cache temperature, commit time and actual publication time require separate evidence.'}


def self_test():
    r = {'id': 1, 'status': 'completed', 'created_at': '2026-01-01T00:00:00Z',
         'run_started_at': '2026-01-01T00:00:03Z', 'updated_at': '2026-01-01T00:00:30Z'}
    j = {'name': 'build', 'started_at': '2026-01-01T00:00:05Z',
         'completed_at': '2026-01-01T00:00:15Z', 'steps': [{'name': 'Compile',
         'started_at': '2026-01-01T00:00:07Z', 'completed_at': '2026-01-01T00:00:12Z', 'conclusion': 'success'}]}
    m = measure(r, [j, dict(j, name='test')])
    assert m['workflow_start_delay_seconds'] == 3
    assert m['workflow_elapsed_seconds'] == 30
    assert m['runner_seconds'] == 20
    assert m['jobs'][0]['queue_or_dependency_seconds'] == 5
    assert m['jobs'][0]['steps'][0]['seconds'] == 5
    assert measure(dict(r, status='in_progress'), [dict(j, completed_at=None)])['runner_seconds'] is None
    assert measure(r, [])['runner_seconds'] is None
    assert seconds(j['completed_at'], j['started_at']) is None
    print('PASS: duration, parallel runner consumption, missing and reversed timestamps')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('run', nargs='?', type=pathlib.Path)
    p.add_argument('jobs', nargs='?', type=pathlib.Path)
    p.add_argument('--self-test', action='store_true')
    args = p.parse_args()
    if args.self_test:
        self_test()
    else:
        if not args.run or not args.jobs:
            p.error('supply run JSON and jobs JSON, or --self-test')
        run = json.loads(args.run.read_text())
        jobs = json.loads(args.jobs.read_text())
        if isinstance(jobs, dict):
            if jobs.get('total_count', len(jobs['jobs'])) != len(jobs['jobs']):
                p.error('incomplete job list; retrieve every page')
            jobs = jobs['jobs']
        print(json.dumps(measure(run, jobs), indent=2))
