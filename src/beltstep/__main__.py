import argparse
import json
from pathlib import Path
import sys

from .gateway.application import Application
from .gateway.service import serve
from .lab.service import Lab


def cli(argv=None):
    parser = argparse.ArgumentParser(description='Inspect and apply conveyor-head training gradients')
    parser.add_argument('--db', default='beltstep.sqlite3')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('demo')
    inspect = commands.add_parser('inspect')
    inspect.add_argument('--revision', type=int, default=4)
    for command in ('bench', 'fuzz', 'sweep'):
        child = commands.add_parser(command)
        child.add_argument('--size', type=int, default=1500 if command != 'fuzz' else 241)
        child.add_argument('--seed', type=int, default=41)
        child.add_argument('--passes', type=int, default=5 if command != 'fuzz' else 16)
    server = commands.add_parser('serve')
    server.add_argument('--host', default='127.0.0.1')
    server.add_argument('--port', type=int, default=21280)
    request = commands.add_parser('request')
    request.add_argument('method', choices=['GET', 'POST'])
    request.add_argument('target')
    request.add_argument('payload', nargs='?', type=Path)
    args = parser.parse_args(argv)
    lab = Lab(args.db)
    try:
        if args.command == 'serve':
            serve(args.db, args.host, args.port)
            return 0
        if args.command == 'request':
            body = json.loads(args.payload.read_text()) if args.payload else {}
            code, result = Application(args.db).respond(args.method, args.target, body)
        else:
            code = 200
            if args.command == 'demo':
                result = lab.demo()
            elif args.command == 'inspect':
                result = lab.inspect(revision=args.revision)
            else:
                result = getattr(lab, args.command)(args.size, args.seed, args.passes)
    except (KeyError, ValueError, OSError) as exc:
        code, result = 400, {'error': str(exc)}
    print(json.dumps(result, allow_nan=False, ensure_ascii=False, sort_keys=True))
    return int(code >= 400 or (args.command == 'fuzz' and isinstance(result, dict) and result.get('equal') is False))


if __name__ == '__main__':
    sys.exit(cli())
