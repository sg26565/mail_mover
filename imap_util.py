"""IMAP credentials: read and write a credentials file, connect and log in.

Credentials file (INI, all keys in [DEFAULT]):

    host = imap.example.com      # required
    username = user@example.com  # required
    password = ...               # required
    port = 993                   # optional, default 993
    ssl = true                   # optional, default true; false = plain IMAP without STARTTLS
    ssl_ca_file = /path/ca.crt   # optional, CA file instead of the system trust store

Run as a script to create such a file:

    python imap_util.py -n <host> -u <user> -f <file> [-p <port>] [--no-ssl] [--ssl_ca_file <path>]

Without -x the password is prompted, so it does not end up in the shell history.
"""

import logging
import ssl
from argparse import ArgumentParser, BooleanOptionalAction
from configparser import ConfigParser
from dataclasses import dataclass
from getpass import getpass
from typing import TypeVar

from imapclient import IMAPClient

# type var needed to declare return type of load
T = TypeVar('T', bound='IMAPCredentials')
# all keys live in the INI default section, the file needs no section header of its own
SECTION = 'DEFAULT'
LOGGER = logging.getLogger(__name__)


@dataclass
class IMAPCredentials:
    """A helper class to handle credentials for IMAPClient"""

    host: str
    username: str
    password: str
    port: int = 993
    ssl: bool = True
    ssl_ca_file: str = None
    # seconds; without a timeout a stalled server blocks the job forever
    timeout: float = 60

    @classmethod
    def load(_cls: type[T], filename: str) -> T:
        """Load credentials from file; optional keys keep their defaults when missing."""
        config = ConfigParser()

        with open(filename) as file:
            config.read_file(file)

        host = config.get(SECTION, 'host')
        username = config.get(SECTION, 'username')
        password = config.get(SECTION, 'password')

        result = IMAPCredentials(host, username, password)

        if config.has_option(SECTION, 'port'):
            result.port = config.getint(SECTION, 'port')

        if config.has_option(SECTION, 'ssl'):
            result.ssl = config.getboolean(SECTION, 'ssl')

        if config.has_option(SECTION, 'ssl_ca_file'):
            result.ssl_ca_file = config.get(SECTION, 'ssl_ca_file')

        LOGGER.info('retrieved credentials from file %s', filename)

        return result

    def store(self: T, filename: str):
        """Store credentials to file. The password is written in plain text."""
        config = ConfigParser()

        # ConfigParser only accepts strings
        config.set(SECTION, 'host', self.host)
        config.set(SECTION, 'port', str(self.port))
        config.set(SECTION, 'username', self.username)
        config.set(SECTION, 'password', self.password)
        config.set(SECTION, 'ssl', str(self.ssl))
        if self.ssl_ca_file:
            config.set(SECTION, 'ssl_ca_file', self.ssl_ca_file)

        with open(filename, 'w') as file:
            config.write(file)

        LOGGER.info('stored credentials to file %s', filename)

    def connect(self: T) -> IMAPClient:
        """Connect to the IMAP server and log in; raises on connection or login errors."""
        # None lets IMAPClient use the system trust store
        ssl_context = None
        if self.ssl and self.ssl_ca_file:
            ssl_context = ssl.create_default_context(cafile=self.ssl_ca_file)

        client = IMAPClient(host=self.host, port=self.port, ssl=self.ssl, ssl_context=ssl_context, timeout=self.timeout)
        client.login(username=self.username, password=self.password)

        # log as URL without the password; '@' in the user name is escaped to keep the URL readable
        LOGGER.info(
            'connected to server imap://%s@%s:%d?ssl=%r',
            self.username.replace('@', '%40'),
            self.host,
            self.port,
            self.ssl,
        )

        return client


if __name__ == '__main__':
    # create a credentials file, see the module docstring
    parser = ArgumentParser(description='Store IMAP Credentials')
    parser.add_argument('-n', '--host', required=True, help='IMAP server host name')
    parser.add_argument('-p', '--port', type=int, default=993, help='IMAP server port (default=993)')
    parser.add_argument('-u', '--username', metavar='USER', required=True, help='Mailbox user name')
    parser.add_argument(
        '-x', '--password', metavar='PWD', help='Mailbox password (prompted if omitted, keeps it out of the history)'
    )
    parser.add_argument('-f', '--file', required=True, help='Filename to store credentials')
    parser.add_argument(
        '--ssl', action=BooleanOptionalAction, default=True, help='connect via TLS (default), --no-ssl for plain IMAP'
    )
    parser.add_argument('--ssl_ca_file', required=False, help='Issuer Certificate')

    args = parser.parse_args()

    IMAPCredentials(
        host=args.host,
        port=args.port,
        username=args.username,
        password=args.password if args.password is not None else getpass('Password: '),
        ssl=args.ssl,
        ssl_ca_file=args.ssl_ca_file,
    ).store(args.file)
