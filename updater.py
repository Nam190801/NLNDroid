"""Secure GitHub Releases updater for NLNDroid.

Author: Nguyen Nam
- Zero third-party update servers, zero analytics.
- Only communicates over HTTPS with api.github.com / github.com /
  objects.githubusercontent.com / release-assets.githubusercontent.com.
- Strict redirect validation prevents leaving allowed HTTPS hosts.
- Requires valid SHA-256 verification (GitHub asset digest or SHA256SUMS.txt)
  before allowing installation.
"""
import hashlib
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import NamedTuple


# Set your GitHub repository here as 'OWNER/REPO', e.g. 'nguyennam/NLNDroid'.
# Can also be overridden locally in %LOCALAPPDATA%\NLNDroid\github-repo.txt.
GITHUB_REPO = 'Nam190801/NLNDroid'

ALLOWED_API_HOSTS = ('api.github.com',)
ALLOWED_DOWNLOAD_HOSTS = (
    'github.com',
    'objects.githubusercontent.com',
    'release-assets.githubusercontent.com',
)
USER_AGENT = 'NLNDroid-Updater/1.0'
REPO_PATTERN = re.compile(r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$')
SHA256_PATTERN = re.compile(r'^[0-9a-f]{64}$')


def _ssl_context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _validate_url(url, allowed_hosts):
    parsed = urllib.parse.urlparse(str(url))
    host = (parsed.hostname or '').lower()
    if parsed.scheme != 'https':
        raise ValueError('Bị chặn: liên kết cập nhật phải dùng HTTPS.')
    if parsed.username or parsed.password:
        raise ValueError('Bị chặn: liên kết cập nhật không được chứa thông tin đăng nhập.')
    if host not in allowed_hosts:
        raise ValueError(f'Bị chặn: tên miền cập nhật không nằm trong danh sách GitHub tin cậy ({host}).')
    return str(url)


class _StrictRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed_hosts):
        self._allowed_hosts = allowed_hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_url(newurl, self._allowed_hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_github(request, allowed_hosts, timeout):
    url = request.full_url if isinstance(request, urllib.request.Request) else str(request)
    _validate_url(url, allowed_hosts)
    opener = urllib.request.build_opener(
        _StrictRedirectHandler(allowed_hosts),
        urllib.request.HTTPSHandler(context=_ssl_context()),
    )
    return opener.open(request, timeout=timeout)


def _repo_override_path():
    if os.name == 'nt':
        base = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'NLNDroid'
    elif os.uname().sysname == 'Darwin':
        base = Path.home() / 'Library' / 'Application Support' / 'NLNDroid'
    else:
        base = Path.home() / '.local' / 'share' / 'NLNDroid'
    return base / 'github-repo.txt'


def get_configured_repo(explicit_repo=None):
    if explicit_repo is not None:
        candidate = str(explicit_repo).strip()
        return candidate if REPO_PATTERN.fullmatch(candidate) else ''
    candidate = str(GITHUB_REPO).strip()
    if REPO_PATTERN.fullmatch(candidate):
        return candidate
    override = _repo_override_path()
    try:
        if override.is_file():
            saved = override.read_text(encoding='utf-8').strip()
            if REPO_PATTERN.fullmatch(saved):
                return saved
    except OSError:
        pass
    return ''


class UpdateCancelled(Exception):
    pass


class ReleaseInfo(NamedTuple):
    version: str
    url: str
    sha256: str
    notes: str
    mandatory: bool = False
    html_url: str = ''
    size_bytes: int = 0


def parse_version(value):
    if not isinstance(value, str):
        return ()
    parts = re.findall(r'\d+', value)
    return tuple(int(part) for part in parts)


def is_newer(remote_version, current_version):
    remote = parse_version(remote_version)
    current = parse_version(current_version)
    if not remote or not current:
        return False
    width = max(len(remote), len(current))
    r_pad = remote + (0,) * (width - len(remote))
    c_pad = current + (0,) * (width - len(current))
    return r_pad > c_pad


def _parse_sha256_sums(text, asset_name):
    target = asset_name.lower()
    for line in (text or '').splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        digest = parts[0].strip().lower()
        name = parts[1].strip().lstrip('*').replace('\\', '/')
        base = name.rsplit('/', 1)[-1].lower()
        if base == target and SHA256_PATTERN.fullmatch(digest):
            return digest
    return ''


def _fetch_sha256_from_sums_asset(assets, target_name, timeout=10):
    for asset in assets:
        name = str(asset.get('name', '')).strip()
        if name.lower() in ('sha256sums.txt', 'sha256sums', 'checksums.txt'):
            sums_url = str(asset.get('browser_download_url', '')).strip()
            if not sums_url:
                continue
            req = urllib.request.Request(sums_url, headers={'User-Agent': USER_AGENT})
            with _open_github(req, ALLOWED_DOWNLOAD_HOSTS, timeout=timeout) as resp:
                raw = resp.read(128 * 1024).decode('utf-8', errors='replace')
            found = _parse_sha256_sums(raw, target_name)
            if found:
                return found
    return ''


def _pick_windows_asset(assets):
    if not isinstance(assets, list):
        return None
    preferred = []
    fallback = []
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get('name', '')).strip()
        low = name.lower()
        if not low.endswith('.exe'):
            continue
        if 'nlndroid-setup' in low or 'setup' in low:
            preferred.append(asset)
        else:
            fallback.append(asset)
    return (preferred or fallback or [None])[0]


def check_for_update(current_version, repo=None, timeout=10, raise_if_unconfigured=False):
    target_repo = get_configured_repo(repo)
    if not target_repo:
        if raise_if_unconfigured:
            raise ValueError(
                'Chưa cấu hình kho GitHub Releases (owner/repo). '
                'Hãy đặt GITHUB_REPO trong updater.py hoặc build bằng build-installer.ps1 -GithubRepo "owner/repo".'
            )
        return None

    api_url = f'https://api.github.com/repos/{target_repo}/releases/latest'
    req = urllib.request.Request(
        api_url,
        headers={
            'User-Agent': USER_AGENT,
            'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28',
        },
    )
    try:
        with _open_github(req, ALLOWED_API_HOSTS, timeout=timeout) as resp:
            payload = json.loads(resp.read(512 * 1024).decode('utf-8'))
    except urllib.error.HTTPError as err:
        if err.code == 404:
            return None
        raise RuntimeError(f'Không kiểm tra được bản phát hành trên GitHub (HTTP {err.code}).') from err

    if not isinstance(payload, dict):
        raise ValueError('Dữ liệu phát hành từ GitHub không hợp lệ.')
    if payload.get('draft') or payload.get('prerelease'):
        return None

    tag = str(payload.get('tag_name', '')).strip()
    version = tag.lstrip('vV').strip()
    if not version or not is_newer(version, current_version):
        return None

    assets = payload.get('assets') or []
    asset = _pick_windows_asset(assets)
    if asset is None:
        raise ValueError(f'Bản phát hành {tag} chưa có bộ cài Windows (.exe) đính kèm.')

    asset_name = str(asset.get('name', '')).strip()
    download_url = str(asset.get('browser_download_url', '')).strip()
    _validate_url(download_url, ALLOWED_DOWNLOAD_HOSTS)

    # Extract SHA-256 from GitHub's native asset digest OR companion SHA256SUMS.txt
    sha256 = ''
    digest_field = str(asset.get('digest') or '').strip().lower()
    if digest_field.startswith('sha256:'):
        candidate = digest_field.split(':', 1)[1].strip()
        if SHA256_PATTERN.fullmatch(candidate):
            sha256 = candidate
    if not sha256:
        sha256 = _fetch_sha256_from_sums_asset(assets, asset_name, timeout=timeout)
    if not SHA256_PATTERN.fullmatch(sha256):
        raise ValueError(
            f'Bản phát hành {tag} thiếu mã kiểm tra toàn vẹn SHA-256 (digest hoặc SHA256SUMS.txt). Đã hủy để bảo vệ máy.'
        )

    notes = str(payload.get('body') or '').strip()
    html_url = str(payload.get('html_url') or '').strip()
    size_bytes = int(asset.get('size') or 0)
    return ReleaseInfo(version=version, url=download_url, sha256=sha256, notes=notes,
                       mandatory=False, html_url=html_url, size_bytes=size_bytes)


def _sha256_file(path, cancel_event):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise UpdateCancelled()
            chunk = handle.read(512 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest().lower()


def download_update(release, target_dir, cancel_event, progress_callback):
    _validate_url(release.url, ALLOWED_DOWNLOAD_HOSTS)
    if not SHA256_PATTERN.fullmatch(str(release.sha256 or '').lower()):
        raise ValueError('Thiếu mã xác thực SHA-256 hợp lệ.')

    target_dir = Path(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_ver = re.sub(r'[^0-9A-Za-z._-]', '_', str(release.version))
    final_path = target_dir / f'NLNDroid-Setup-{safe_ver}.exe'
    part_path = target_dir / f'NLNDroid-Setup-{safe_ver}.exe.part'

    if final_path.is_file() and _sha256_file(final_path, cancel_event) == release.sha256.lower():
        if progress_callback:
            progress_callback('Bản cập nhật đã sẵn sàng', f'Đã xác thực SHA-256 cho NLNDroid {release.version}.', 1.0)
        return final_path

    if progress_callback:
        progress_callback(f'Đang tải NLNDroid {release.version}', 'Đang kết nối GitHub Releases…', 0.02)

    req = urllib.request.Request(release.url, headers={'User-Agent': USER_AGENT})
    with _open_github(req, ALLOWED_DOWNLOAD_HOSTS, timeout=30) as resp:
        total_header = resp.headers.get('Content-Length')
        total_size = int(total_header) if total_header and total_header.isdigit() else int(release.size_bytes or 0)
        downloaded = 0
        started = time.monotonic()
        last_report = 0.0
        digest = hashlib.sha256()
        with part_path.open('wb') as out:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    out.close()
                    part_path.unlink(missing_ok=True)
                    raise UpdateCancelled()
                chunk = resp.read(128 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
                downloaded += len(chunk)
                now = time.monotonic()
                if progress_callback and (now - last_report >= 0.15):
                    elapsed = max(now - started, 0.05)
                    speed_mb = (downloaded / (1024 * 1024)) / elapsed
                    if total_size > 0:
                        frac = min(downloaded / total_size, 0.98)
                        pct = int(round(frac * 100))
                        detail = f'{downloaded / (1024 * 1024):.1f} / {total_size / (1024 * 1024):.1f} MB · {speed_mb:.1f} MB/s'
                        progress_callback(f'Đang tải cập nhật ({pct}%)', detail, frac)
                    else:
                        detail = f'Đã tải {downloaded / (1024 * 1024):.1f} MB · {speed_mb:.1f} MB/s'
                        progress_callback('Đang tải cập nhật', detail, 0.5)
                    last_report = now

    if digest.hexdigest().lower() != release.sha256.lower():
        part_path.unlink(missing_ok=True)
        raise RuntimeError('Tệp cập nhật không khớp mã bảo mật SHA-256. Đã hủy để bảo vệ máy.')

    part_path.replace(final_path)
    if progress_callback:
        progress_callback('Đang mở bộ cài bản mới', f'Đã xác thực SHA-256 cho NLNDroid {release.version}.', 1.0)
    return final_path
