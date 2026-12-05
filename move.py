"""One-off migration of a Gmail mailbox to Strato (legacy, not part of the container image).

Usage: python move.py <context>

Reads <context>_google.ini (source) and <context>_strato.ini (target) from the current directory and copies
every message without deleting it from the source: first the fixed Gmail system folders (see the mapping
below), then all other labels as folders of the same name with '.' as delimiter.

Every message is cached as JSON in <script dir>/<context>/<target folder>/<source uid>.json. After a
successful APPEND the target UID is added there, so a restarted run skips messages already copied.

Known issues, kept as is because the migration is done: the target folder is selected before it is created,
the subfolder loop also tries to create the empty folder name '', msg.as_string() may alter the raw message,
and the APPEND status check matches only one server's wording.
"""

import email
import json
import os
import re
from collections.abc import Iterable
from datetime import datetime
from os import path
from sys import argv

from imapclient import IMAPClient

from imap_util import IMAPCredentials

# APPEND response with UIDPLUS (RFC 4315): [APPENDUID <uidvalidity> <uid>] <status text>
_PATTERN = re.compile(r'\[APPENDUID ([0-9]+) ([0-9]+)\] (.*)')


def load_message(server: IMAPClient, folder: set[str], uid: int, cache_dir: str):
    """Load a mail message from the cache or, if not cached yet, from the IMAP server.

    folder is a (source, target) pair; the cache is keyed by target folder and source UID.
    """
    cache_file = path.join(cache_dir, folder[1], f'{uid}.json')
    os.makedirs(path.dirname(cache_file), exist_ok=True)

    if path.exists(cache_file):
        # read from cache
        with open(cache_file, encoding='utf-8') as f:
            data = json.load(f)
    else:
        # read from server
        response = server.fetch(uid, data=['INTERNALDATE', 'FLAGS', 'RFC822'])[uid]
        rfc822 = response[b'RFC822']
        msg = email.message_from_bytes(rfc822)
        data = {
            'source_folder': folder[0],
            'source_uid': uid,
            'time': response[b'INTERNALDATE'].isoformat(),
            'flags': [f.decode() for f in response[b'FLAGS']],
            'rfc822': msg.as_string(),  # base64.encodebytes(rfc822).decode(),
            'msg': {k: str(v) for k, v in msg.items()},
        }
        with open(cache_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=4)

    return data


def store_message(server: IMAPClient, folder: set[str], uid: int, message: dict, cache_dir: str):
    """Append a message to the target folder unless the cache shows it was copied already.

    Records the target UID in the cache file, which makes a restarted run skip this message.
    """
    if 'target_uid' not in message:
        response = server.append(
            folder=folder[1],
            msg=message['rfc822'].encode(),
            flags=message['flags'],
            msg_time=datetime.fromisoformat(message['time']),
        ).decode()
        ts, target_uid, status = _PATTERN.fullmatch(response).groups()

        if status != 'APPEND completed':
            raise Exception(f'Could not append message {uid} to {folder[1]}!')
        else:
            message['target_uid'] = int(target_uid)
            message['target_folder'] = folder[1]

            cache_file = path.join(cache_dir, folder[1], f'{uid}.json')
            with open(cache_file, 'w') as f:
                json.dump(message, f, indent=4)


# copies only; the source mailbox is opened read-only and stays unchanged
def move_messages(from_server: IMAPClient, to_server: IMAPClient, folders: Iterable[set[str]], cache_dir: str):
    for folder_name in folders:
        print(f'Selecting {folder_name[0]} -> {folder_name[1]}.')

        if from_server.folder_exists(folder_name[0]):
            from_server.select_folder(folder_name[0], readonly=True)
            to_server.select_folder(folder_name[1])
            uids = from_server.search()
            # total = len(uids)

            if not to_server.folder_exists(folder_name[1]):
                to_server.create_folder(folder_name[1])

            for _, uid in enumerate(uids):
                message = load_message(from_server, folder_name, uid, cache_dir)
                store_message(to_server, folder_name, uid, message, cache_dir)

            from_server.close_folder()
            to_server.close_folder()


if __name__ == '__main__':
    context = argv[1]

    imap_in = IMAPCredentials.load(f'{context}_google.ini').connect()
    imap_out = IMAPCredentials.load(f'{context}_strato.ini').connect()

    programm_dir = path.abspath(path.dirname(argv[0]))
    cache_dir = path.join(programm_dir, context)
    if not path.exists(cache_dir):
        os.makedirs(cache_dir)

    # Loop through all common foldes
    move_messages(
        imap_in,
        imap_out,
        (
            ('INBOX', 'INBOX'),
            ('[Gmail]/Archiv', 'Archive'),
            ('[Gmail]/Entwürfe', 'Drafts'),
            ('[Gmail]/Gesendet', 'Sent Items'),
            ('[Gmail]/Papierkorb', 'Trash'),
            ('[Gmail]/Spam', 'Spam'),
        ),
        cache_dir,
    )

    # Gmail labels become folders on the target, created level by level
    target_delimiter = '.'

    for flags, source_delimiter, source_name in imap_in.list_folders():
        if any(f in (rb'\Noselect', rb'\All') for f in flags) or source_name.startswith('[Gmail]'):
            continue

        parts = source_name.split(source_delimiter.decode())

        for i in range(0, len(parts) + 1):
            target_name = target_delimiter.join(parts[:i])

            if not imap_out.folder_exists(target_name):
                print(target_name, 'does not exist')
                imap_out.create_folder(target_name)

        print(source_name, '->', target_delimiter.join(parts))
        move_messages(imap_in, imap_out, ((source_name, target_name),), cache_dir)
