These three helper modules (oauth.py, signing.py, xbox.py) are copied from
https://github.com/ardax12/xbox-cloud-save-downloader, licensed under MIT.
The original license is included as MIT-LICENSE.txt. Save Garage's adapter
(hosted_auth.py) calls only the device-code, P-256 signing, and Xbox token
exchange functions. It does not import the upstream token-cache/session module
and does not write Microsoft or Xbox credentials to disk.
