"""A Starlab folder view that reuses the existing account and transport."""

import os

from app.storage import DriveStorage, LocalStorage, Publication, FILE_ID


class StarlabDriveStorage(DriveStorage):
    def __init__(self, account, folder_id):
        super().__init__(folder_id, account.client_id, account.client_secret,
                         account.refresh_token, client=account.client)
        self.account = account
        self.write_lock = account.write_lock
        self.ready = bool(account.ready and FILE_ID.fullmatch(self.folder_id)
                          and self.folder_id != account.folder_id)

    def _token(self):
        return self.account._token()

    def _request(self, method, path, **kwargs):
        return self.account._request(method, path, **kwargs)

    def close(self):
        # The original application owns and closes the shared HTTP client.
        pass


class StarlabLocalStorage(LocalStorage):
    def allocate(self, certificate_id, origin):
        return Publication(f"{origin}/api/starlab/documents/{certificate_id}/download")


def starlab_storage(account):
    if isinstance(account, DriveStorage):
        return StarlabDriveStorage(account, os.environ.get("STARLAB_GOOGLE_DRIVE_FOLDER_ID", "").strip())
    return StarlabLocalStorage(account.directory / "starlab", account.quota)
