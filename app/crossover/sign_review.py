"""Sign a domain review locally. Private signing keys remain under the reviewer's control."""
import argparse
import getpass
import json
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.serialization import canonical


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='action',required=True)
    create=commands.add_parser('create-key')
    create.add_argument('key',type=Path)
    sign=commands.add_parser('sign')
    sign.add_argument('key',type=Path)
    sign.add_argument('review',type=Path)
    args=parser.parse_args()
    password=getpass.getpass('Key passphrase: ').encode('utf-8')
    if args.action=='create-key':
        key=Ed25519PrivateKey.generate()
        content=key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.BestAvailableEncryption(password))
        with args.key.open('xb') as handle:handle.write(content)
        print(key.public_key().public_bytes_raw().hex())
    else:
        key=serialization.load_pem_private_key(args.key.read_bytes(),password)
        if not isinstance(key,Ed25519PrivateKey):raise SystemExit('Expected an Ed25519 key.')
        request=json.loads(args.review.read_text(encoding='utf-8-sig'))
        print(key.sign(canonical(request).encode('utf-8')).hex())


if __name__=='__main__':main()
