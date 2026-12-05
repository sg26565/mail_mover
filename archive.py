"""Move messages in the Archive folder into subfolder according to their receive date."""

import logging
from email.header import decode_header
from sys import argv

from imapclient.response_types import Envelope

from imap_util import IMAPCredentials

ARCHIVE = b'\\Archive'
INTERNALDATE = b'INTERNALDATE'
ENVELOPE = b'ENVELOPE'
DELIMITER = '.'
LOGGER = logging.getLogger(__name__)


def decode_subject(raw: bytes | None) -> str:
    """Decode an RFC 2047 encoded subject; undecodable parts are replaced instead of raising."""
    subject = ''
    for word, encoding in decode_header((raw or b'').decode(errors='replace')):
        if isinstance(word, str):
            subject += word
        else:
            try:
                subject += word.decode(encoding or 'utf-8', errors='replace')
            except LookupError:
                # unknown charset
                subject += word.decode(errors='replace')
    return subject


if __name__ == '__main__':
    logging.basicConfig(
        level=logging.INFO,
    )

    context = argv[1]

    server = IMAPCredentials.load(context).connect()

    # retrieve the name of the folder having the \Archive flag
    archive_folder = server.find_special_folder(ARCHIVE)
    LOGGER.info('archive folder is %s', archive_folder)

    # retrieve a list of 2nd level archive subfolders
    folders = server.list_folders(archive_folder)
    subfolders = {}
    for _flags, delimiter, name in folders:
        DELIMITER = delimiter.decode()
        names = name.split(DELIMITER)
        if len(names) == 2:
            subfolders[names[1]] = name  # folder_name: folder_path

    try:
        # fetch all messages in the archive folder
        server.select_folder(archive_folder)
        messages = server.fetch(server.search(), [ENVELOPE, INTERNALDATE])

        to_move = {}
        for uid, message in messages.items():
            envelope: Envelope = message[ENVELOPE]
            subject = decode_subject(envelope.subject)

            # use the receive date; fall back to the Date header if the server provides none
            date = message.get(INTERNALDATE) or envelope.date
            if date is None:
                LOGGER.warning('skipped message %s "%s": no receive date and no Date header', uid, subject)
                continue
            name = str(date.year)

            # lookup path
            path = subfolders.get(name, f'{archive_folder}{DELIMITER}{name}')

            # create folder if it does not exist
            if name not in subfolders:
                server.create_folder(path)
                subfolders[name] = path
                LOGGER.info('new archive folder %s', path)

            target = to_move.setdefault(path, {})
            target.setdefault('uids', []).append(uid)
            target.setdefault('names', []).append(subject)

        # move messages to target folder bulk
        for path, data in to_move.items():
            uids, names = data['uids'], data['names']
            server.move(uids, path)

            for i in range(0, len(uids)):
                LOGGER.info('moved message %s "%s" to %s', uids[i], names[i], path)

    finally:
        server.close_folder()

    server.logout()
