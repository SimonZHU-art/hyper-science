"""Local CLI: python -m prototype.cli --help."""
import argparse
import json
from pathlib import Path
from prototype.core import Lab


def main():
    p = argparse.ArgumentParser(description='Hyper Science local technical prototype')
    p.add_argument('--db', required=True)
    sub = p.add_subparsers(dest='command', required=True)
    grant = sub.add_parser('grant', help='trusted local operator only')
    grant.add_argument('asset')
    run = sub.add_parser('run')
    run.add_argument('case')
    run.add_argument('--asset', required=True)
    run.add_argument('--key', required=True)
    show = sub.add_parser('show'); show.add_argument('job')
    exp = sub.add_parser('export'); exp.add_argument('job'); exp.add_argument('destination')
    sub.add_parser('recover', help='stop workers before recovery')
    args = p.parse_args()
    lab = Lab(args.db)
    try:
        if args.command == 'grant':
            for action in ('read', 'run'):
                lab.auth.grant('local', 'local', args.asset, action)
            result = {'granted': args.asset, 'scope': 'local OS account; not network authentication'}
        elif args.command == 'run':
            case = json.loads(Path(args.case).read_text(encoding='utf-8'))
            job = lab.submit(case, 'local', 'local', args.asset, args.key)
            if lab.report(job, 'local', 'local')['job']['state'] == 'queued':
                lab.run(job, 'local', 'local')
            result = lab.report(job, 'local', 'local')
        elif args.command == 'show':
            result = lab.report(args.job, 'local', 'local')
        elif args.command == 'export':
            result = lab.export(args.job, 'local', 'local', args.destination)
        else:
            result = {'recovered': lab.recover()}
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        lab.close()


if __name__ == '__main__':
    main()
