"""Fixed-origin member-admin API; credentials and tokens never enter receipts."""

import asyncio
import json
import os
from pathlib import Path

import httpx

BASE_URL = "https://api.ansimk.com"


class MembersError(RuntimeError):
    pass


class MembersRejected(MembersError):
    """An explicit client-error response rejected the write."""


class MembersNotFound(MembersRejected):
    """The requested member-admin resource returned HTTP 404."""


class AnsimkMembersClient:
    def __init__(self, http, credential_file):
        self.http = http
        self.credential_file = Path(credential_file)
        self._token = None

    @classmethod
    def from_env(cls, http):
        return cls(
            http,
            os.getenv(
                "AX768_MEMBERS_CREDENTIALS_FILE",
                str(
                    Path.home() / ".local/share/nexgent/ansimk-members-credentials.json"
                ),
            ),
        )

    async def credentials(self):
        def read():
            try:
                if (
                    self.credential_file.stat().st_mode & 0o077
                    or self.credential_file.stat().st_size > 8000
                ):
                    raise ValueError()
                value = json.loads(self.credential_file.read_text())
                if not isinstance(value, dict) or set(value) != {
                    "username",
                    "password",
                }:
                    raise ValueError()
                if any(
                    not isinstance(x, str) or not x or len(x) > 1000
                    for x in value.values()
                ):
                    raise ValueError()
                return value
            except (OSError, ValueError):
                raise MembersError(
                    "가입자 관리 로그인 파일과 권한(600)을 확인해 주세요."
                ) from None

        return await asyncio.to_thread(read)

    async def login(self):
        credentials = await self.credentials()
        value = await self._request("POST", "/token/", json=credentials)
        token = value.get("access") if isinstance(value, dict) else None
        if not isinstance(token, str) or not token or len(token) > 16000:
            raise MembersError("가입자 관리 로그인 응답을 확인하지 못했습니다.")
        self._token = token

    async def _request(
        self, method, path, *, allow_empty=False, allow_created=False, **kwargs
    ):
        headers = {"Authorization": f"Bearer {self._token}"} if self._token else {}
        try:
            response = await self.http.request(
                method, BASE_URL + path, headers=headers, **kwargs
            )
        except httpx.HTTPError:
            raise MembersError("가입자 관리 연결 결과를 확인하지 못했습니다.") from None
        if response.status_code == 404:
            raise MembersNotFound("가입자 관리 기록을 찾지 못했습니다 (HTTP 404).")
        if 400 <= response.status_code < 500:
            raise MembersRejected(
                f"가입자 관리 요청이 거부되었습니다 (HTTP {response.status_code})."
            )
        if (
            allow_empty
            and response.status_code
            in ((200, 201, 204) if allow_created else (200, 204))
            and not response.content
        ):
            return None
        if (
            response.status_code not in ((200, 201) if allow_created else (200,))
            or len(response.content) > 1_000_000
        ):
            raise MembersError("가입자 관리 응답을 확인하지 못했습니다.")
        try:
            return response.json()
        except ValueError:
            raise MembersError("가입자 관리 응답 형식이 올바르지 않습니다.") from None

    async def search(self, name):
        return await self._search("/api/admin/wards/", name)

    async def search_guardians(self, mobile):
        return await self._search("/api/admin/guardians/", mobile)

    async def _search(self, path, query):
        rows, seen, expected = [], set(), None
        for page in range(1, 11):
            value = await self._request(
                "GET",
                path,
                params={"search": query, "page": page, "pageSize": 50},
            )
            if (
                not isinstance(value, dict)
                or type(value.get("totalItemCount")) is not int
                or not isinstance(value.get("data"), list)
            ):
                raise MembersError("가입자 검색 결과 형식이 올바르지 않습니다.")
            total, batch = value["totalItemCount"], value["data"]
            if (
                not 0 <= total <= 500
                or (expected is not None and expected != total)
                or len(batch) > 50
            ):
                raise MembersError(
                    "검색 결과가 너무 많거나 변경되었습니다. 이름과 주소를 확인해 주세요."
                )
            expected = total
            for row in batch:
                if (
                    not isinstance(row, dict)
                    or type(row.get("id")) is not int
                    or row["id"] <= 0
                    or row["id"] in seen
                ):
                    raise MembersError(
                        "가입자 검색 결과가 변경되었습니다. 다시 검색해 주세요."
                    )
                seen.add(row["id"])
                rows.append(row)
            if len(rows) == total:
                return rows
            if not batch or len(rows) > total:
                break
        raise MembersError("전체 가입자 검색 결과를 확인하지 못해 저장하지 않았습니다.")

    async def detail(self, member_id):
        value = await self._request("GET", f"/api/admin/wards/{member_id}/")
        if not isinstance(value, dict) or not isinstance(value.get("data"), dict):
            raise MembersError("가입자 상세 정보 형식이 올바르지 않습니다.")
        row = value["data"]
        if type(row.get("id")) is not int or row["id"] != member_id:
            raise MembersError("가입자 식별 정보가 일치하지 않아 중단했습니다.")
        return row

    async def write_notes(self, member_id, notes):
        # No automatic retries: a timeout can follow an already committed write.
        await self._request(
            "PUT",
            f"/api/admin/wards/{member_id}/update/",
            json={"general_notes": notes},
        )

    async def update_member_fields(self, member_id, fields):
        # One request keeps profile corrections and their history together.
        # The caller owns preflight and readback; ambiguous writes are not retried.
        await self._request(
            "PUT", f"/api/admin/wards/{member_id}/update/", json=fields
        )

    async def guardian(self, guardian_id):
        value = await self._request("GET", f"/api/admin/guardians/{guardian_id}/")
        row = value.get("data") if isinstance(value, dict) else None
        if (
            not isinstance(row, dict)
            or type(row.get("id")) is not int
            or row["id"] != guardian_id
        ):
            raise MembersError("보호자 식별 정보가 일치하지 않습니다.")
        return row

    async def create_member(self, data):
        return await self._request(
            "POST", "/api/admin/wards/create/", json=data, allow_created=True
        )

    async def create_guardian(self, name, mobile):
        return await self._request(
            "POST",
            "/api/admin/guardians/create/",
            json={"full_name": name, "mobile": mobile},
            allow_created=True,
        )

    async def update_guardian_mobile(self, guardian_id, mobile):
        # Caller pins the guardian/member link and reads the result back.
        await self._request(
            "PUT", f"/api/admin/guardians/{guardian_id}/update/",
            json={"mobile": mobile}, allow_empty=True,
        )

    async def link_guardian(self, guardian_id, member_id, relation):
        await self._request(
            "POST",
            f"/api/admin/guardians/{guardian_id}/wards/add/",
            json={"ward_id": member_id, "relation": relation},
            allow_created=True,
            allow_empty=True,
        )

    async def close_member(self, member_id, full_name, notes):
        await self._request(
            "PUT",
            f"/api/admin/wards/{member_id}/update/",
            json={"full_name": full_name, "general_notes": notes},
        )

    async def uninstall(self, device_id):
        await self._request(
            "POST", f"/api/admin/devices/{device_id}/uninstall/", allow_empty=True
        )

    async def search_devices(self, serial):
        return await self._search("/api/admin/devices/", serial)

    async def install(self, device_id, member_id, place):
        await self._request(
            "POST",
            f"/api/admin/devices/{device_id}/install/",
            json={"ward_pk": member_id, "place": place},
            allow_empty=True,
        )

    async def unlink_guardian(self, member_id, guardian_id):
        await self._request(
            "DELETE",
            f"/api/admin/wards/{member_id}/guardians/{guardian_id}/",
            allow_empty=True,
        )

    async def delete_guardian(self, guardian_id):
        await self._request(
            "DELETE", f"/api/admin/guardians/{guardian_id}/delete/", allow_empty=True
        )

    async def guardian_deleted(self, guardian_id):
        try:
            await self.guardian(guardian_id)
        except MembersNotFound:
            return True
        return False
