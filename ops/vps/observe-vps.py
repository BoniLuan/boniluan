#!/usr/bin/env python3
"""Read-only 30 minute availability/resource observation after maintenance."""
import argparse
import concurrent.futures
import datetime
import json
import pathlib
import subprocess
import time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--seconds', type=int, default=1800)
parser.add_argument('--output', required=True)
args = parser.parse_args()
if args.seconds < 1:
    parser.error('--seconds must be positive')
urls = [
    'https://boniluan.com/health',
    'https://finpulse.boniluan.com/api/v1/health',
    'https://sitio.boniluan.com/health',
    'https://lume.boniluan.com/',
    'https://relay.boniluan.com/',
    'https://vigil.boniluan.com/livez',
    'https://grafana.boniluan.com/api/health',
    'https://status.boniluan.com/',
]

def check(url):
    result = subprocess.run(
        ['curl', '--silent', '--max-time', '10', '-o', '/dev/null', '-w', '%{http_code}', url],
        capture_output=True, text=True, timeout=15,
    )
    expected = '401' if url == 'https://vigil.boniluan.com/livez' else '200'
    return {'url': url, 'status': result.stdout, 'ok': result.returncode == 0 and result.stdout == expected}

def command(arguments):
    return subprocess.check_output(arguments, text=True, timeout=25)

output = pathlib.Path(args.output)
output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
start = time.monotonic()
with output.open('a', buffering=1) as stream:
    while True:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            responses = list(executor.map(check, urls))
        names = command(['docker', 'ps', '--format', '{{.Names}}']).splitlines()
        state_lines = command([
            'docker', 'inspect', '--format',
            '{"id":{{json .Id}},"started_at":{{json .State.StartedAt}},"name":{{json .Name}},"image":{{json .Config.Image}},"restart_count":{{.RestartCount}},"oom_killed":{{.State.OOMKilled}},"status":{{json .State.Status}},"health":{{with index .State "Health"}}{{json .Status}}{{else}}null{{end}}}',
            *names,
        ]).splitlines() if names else []
        states = [json.loads(line) for line in state_lines]
        stats = [json.loads(line) for line in command([
            'docker', 'stats', '--no-stream', '--format', '{{json .}}', *names,
        ]).splitlines()]
        stream.write(json.dumps({
            'utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
            'elapsed_seconds': round(time.monotonic() - start),
            'http': responses, 'containers': states, 'resources': stats,
        }) + '\n')
        remaining = args.seconds - (time.monotonic() - start)
        if remaining <= 0:
            break
        time.sleep(min(30, remaining))
print(f'Observation complete: {output}')
