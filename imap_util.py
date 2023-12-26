import ssl
from argparse import ArgumentParser
from configparser import ConfigParser
from dataclasses import dataclass
from typing import Type, TypeVar

from imapclient import IMAPClient
import logging

# type var needed to declare return type of load
T = TypeVar('T', bound='IMAPCredentials')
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

    @classmethod
    def load(_cls: Type[T], filename: str) -> T:
        """Load credentials from file."""
        config = ConfigParser()

        with open(filename, 'r') as file:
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
        """Store credentials to file."""
        config = ConfigParser()

        config.set(SECTION, 'host', self.host)
        config.set(SECTION, 'port', self.port)
        config.set(SECTION, 'username', self.username)
        config.set(SECTION, 'password', self.password)
        config.set(SECTION, 'ssl', str(self.ssl))
        if self.ssl_ca_file:
            config.set(SECTION, 'ssl_ca_file', self.ssl_ca_file)

        with open(filename, 'w') as file:
            config.write(file)

        LOGGER.info('stored credentials to file %s', filename)

    def connect(self: T) -> IMAPClient:
        """Connect to IMAP Server."""
        ssl_context = None
        if self.ssl and self.ssl_ca_file:
            ssl_context = ssl.create_default_context(cafile=self.ssl_ca_file)

        client = IMAPClient(host=self.host, port=self.port,
                            ssl_context=ssl_context)
        client.login(username=self.username, password=self.password)

        LOGGER.info('connected to server imap://%s@%s:%d?ssl=%r', self.username.replace('@','%40'), self.host, self.port, self.ssl)

        return client


if __name__ == '__main__':
    parser = ArgumentParser(description='Store IMAP Credentials')
    parser.add_argument('-n', '--host', required=True,
                        help='IMAP server host name')
    parser.add_argument('-p', '--port', required=False,
                        default=993, help='IMAP server port (default=993)')
    parser.add_argument('-u', '--username', metavar='USER',
                        required=True, help='Mailbox user name')
    parser.add_argument('-x', '--password', metavar='PWD',
                        required=True, help='Mailbox password')
    parser.add_argument('-f', '--file', required=True,
                        help='Filename to store credentials')
    parser.add_argument('--ssl', required=False, default=True)
    parser.add_argument('--ssl_ca_file', required=False,
                        help='Issuer Certificate')

    args = parser.parse_args()

    IMAPCredentials(host=args.host, port=args.port,
                    username=args.username, password=args.password,
                    ssl_ca_file=args.ssl_ca_file).store(args.file)
