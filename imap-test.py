import ssl
from imapclient import IMAPClient

# trust  T-Systems Enterprise Services GmbH root certificate
ssl_context = ssl.create_default_context(cafile='T-TeleSecGlobalRootClass2.crt')

# connect to Google
host_in = 'imap.gmail.com'
username_in = 'oli@treichels.de'
password_in = ''
imap_in = IMAPClient(host=host_in)
imap_in.login(username=username_in, password=password_in)

# connect to Strato
host_out = 'imap.strato.de'
username_out = 'oli@treichels.com'
password_out = ''
imap_out = IMAPClient(host=host_out, ssl_context=ssl_context)
imap_out.login(username=username_out, password=password_out)

# Copy mails from Inbox
imap_in.select_folder('INBOX')
uids = imap_in.search()
for index, uid in enumerate(uids):
    print(f'{index + 1}/{len(uids)}')

    response = imap_in.fetch(uid, data=['INTERNALDATE', 'FLAGS', 'RFC822'])[uid]
    msg_time = response[b'INTERNALDATE']
    flags = response[b'FLAGS']
    message = response[b'RFC822']

    response = imap_out.append(folder='INBOX', msg=message, flags=flags, msg_time=msg_time)
    print(response)
