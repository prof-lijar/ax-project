# AX768 information update: verify a requested new road address

Date: 2026-12-02 (Asia/Seoul)

`정보수정/주소/가입자/기존주소/새주소` already identifies the existing subscriber
using the name and old address. Those records cannot establish the intended new
destination. Previously, any road-shaped new value was copied literally into
the roster and Master profile. `현릉로8길58` therefore passed planning even
though a read-only Kakao Maps lookup returned `서울 서초구 헌릉로8길 58`.

The roster stage now searches the proposed road address in Kakao Maps before
its first write. It retains only results with the same building number,
numbered road segment, compatible explicit locality and supplied unit detail.
One exact road result is accepted. If the road name differs by one character, a bounded,
structured LLM review labels each live map candidate as typo, different or
uncertain. Exactly one typo candidate is required. The selected map address is
then used consistently for the roster write, Master profile update and history
note. The original and corrected strings plus the review reason cross the
backend boundary as `new_address_review`; the Kakao reply displays both.

An absent, conflicting, unclear or failed map/model result stops at the roster
stage before writes. The model cannot invent an address, change a building
number or select a result outside the live map candidates. Parcel-address
changes retain their existing policy and are outside this road-name check.
The Agent Server graph version remains 2 and the desktop request format is
unchanged.

Validation uses mocked map, model, Sheets and Master clients, including the
reported typo, a correct address, a mismatched building number, model rejection,
verified roster/Master propagation and a no-write failure. The focused Agent
Server suite passed 108 cases; the backend response-contract suite passed 157.
A read-only live Kakao Maps lookup of both spellings returned the same single
road result. The configured model independently labeled `현릉로` → `헌릉로` a
typo, and the combined read-only helper selected the complete map address.
The live information-update workflow was not called and no subscriber record
was changed. Agent Server activation was not possible from this session:
`docker ps` cannot access the Docker socket, and `sudo -n true` requires
interactive authentication. On the host, activate the image-backed server with:

```sh
cd /home/nextor-ai-02/nextor_ai/ax-project/nexgent
sudo docker compose -f compose.yaml up -d --build --no-deps agent-server
```

Then verify a user-approved test address in the deployed workflow. Do not use
the reported subscriber as a write test without separate authorization.
