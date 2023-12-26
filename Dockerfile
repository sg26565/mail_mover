FROM python:3.12

WORKDIR /usr/src/app

COPY archive.py imap_util.py requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

CMD ["python", "./archive.py"]