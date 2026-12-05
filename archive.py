"""Move messages in the Archive folder into subfolders according to their receive date.

Usage: python archive.py <credentials file>

The archive folder is found by its SPECIAL-USE flag \\Archive (RFC 6154), so its name differs per provider
and is not configured. Every message in it is moved to <archive>/<year>, e.g. Archive.2026; missing year
folders are created. Subfolders of the archive are not touched, so a second run finds an empty archive
folder and does nothing.

Runs hourly as a Kubernetes CronJob per mailbox (cronjob.yaml). Any exception ends the process with a
non-zero exit code so the job is marked as failed.
"""

import logging
from email.header import decode_header
from sys import argv

from imapclient.response_types import Envelope

from imap_util import IMAPCredentials

# SPECIAL-USE flag of the archive folder
ARCHIVE = b'\\Archive'
# FETCH data items; IMAPClient returns them as bytes keys
INTERNALDATE = b'INTERNALDATE'
ENVELOPE = b'ENVELOPE'
# hierarchy delimiter; only a fallback, the server's delimiter overrides it when the folders are listed
DELIMITER = '.'
LOGGER = logging.getLogger(__name__)


def decode_subject(raw: bytes | None) -> str:
    """Decode an RFC 2047 encoded subject; undecodable parts are replaced instead of raising.

    The subject is only used for logging, so a broken header must never stop the run.
    """
    subject = ''
    # decode_header yields (str, None) for plain text and (bytes, charset) for encoded words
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


def close_quietly(action, what: str):
    """Run a cleanup step; log its failure instead of raising so an earlier exception is not masked."""
    try:
        action()
    except Exception:
        LOGGER.warning('could not %s', what, exc_info=True)


if __name__ == '__main__':
    logging.basicConfig(
        level=logging.INFO,
    )

    context = argv[1]

    server = IMAPCredentials.load(context).connect()

    try:
        # retrieve the name of the folder having the \Archive flag
        archive_folder = server.find_special_folder(ARCHIVE)
        if archive_folder is None:
            raise SystemExit(f'no folder with the {ARCHIVE.decode()} flag; nothing to archive')
        LOGGER.info('archive folder is %s', archive_folder)

        # retrieve the existing year folders, i.e. direct subfolders of the archive (<archive><delimiter><year>);
        # deeper levels are ignored
        folders = server.list_folders(archive_folder)
        subfolders = {}  # year: folder path
        for _flags, delimiter, name in folders:
            DELIMITER = delimiter.decode()
            names = name.split(DELIMITER)
            if len(names) == 2:
                subfolders[names[1]] = name

        # fetch all messages in the archive folder; ENVELOPE carries subject and Date header without
        # downloading the message bodies
        server.select_folder(archive_folder)
        try:
            messages = server.fetch(server.search(), [ENVELOPE, INTERNALDATE])

            # first decide the target of every message, then move them per folder in one MOVE command;
            # nothing is moved if this loop fails
            to_move = {}  # folder path: {'uids': [...], 'names': [subject, ...]}
            for uid, message in messages.items():
                envelope: Envelope = message[ENVELOPE]
                subject = decode_subject(envelope.subject)

                # use the receive date; fall back to the Date header if the server provides none
                date = message.get(INTERNALDATE) or envelope.date
                if date is None:
                    # stays in the archive folder and is reported again on every run
                    LOGGER.warning('skipped message %s "%s": no receive date and no Date header', uid, subject)
                    continue
                name = str(date.year)

                # target folder of this year, existing or to be created
                path = subfolders.get(name, f'{archive_folder}{DELIMITER}{name}')

                # create a missing year folder right away, MOVE needs an existing target; subscribe it so mail
                # clients that only show subscribed folders list it
                if name not in subfolders:
                    server.create_folder(path)
                    server.subscribe_folder(path)
                    subfolders[name] = path
                    LOGGER.info('new archive folder %s', path)

                target = to_move.setdefault(path, {})
                target.setdefault('uids', []).append(uid)
                target.setdefault('names', []).append(subject)

            # one MOVE (RFC 6851) per target folder for all of its messages
            for path, data in to_move.items():
                uids, names = data['uids'], data['names']
                server.move(uids, path)

                for i in range(0, len(uids)):
                    LOGGER.info('moved message %s "%s" to %s', uids[i], names[i], path)

        finally:
            close_quietly(server.close_folder, 'close the archive folder')

    finally:
        close_quietly(server.logout, 'log out')
