FROM python:3.12

RUN useradd -m python

WORKDIR /home/python
USER python

COPY archive.py imap_util.py requirements.txt ./
RUN pip install --user --no-cache-dir --requirement requirements.txt

CMD ["python", "./archive.py"]