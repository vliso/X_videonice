"""对照运行时代码检查文档，避免接口和配置示例过期。"""
import re
from pathlib import Path
from urllib.parse import urlsplit

from config import Config
from server import VIDEO_API_KEY, create_app

ROOT = Path(__file__).resolve().parents[1]


def test_readme_routes_match_application():
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    documented = set(re.findall(r'^\| `(\w+) (/[^`]+)` \|', readme, re.MULTILINE))
    app = create_app(Config())
    try:
        registered = {
            (route.method, route.resource.canonical)
            for route in app.router.routes()
            if route.method != 'HEAD' and route.resource.canonical not in {'/', '/static'}
        }
        assert documented == registered
    finally:
        app[VIDEO_API_KEY].cleanup_all()


def test_example_matches_config_fields_and_defaults():
    example = ROOT / '.env.example'
    keys = re.findall(r'^([A-Z][A-Z0-9_]*)=', example.read_text(encoding='utf-8'), re.MULTILINE)
    assert sorted(keys) == sorted(key.upper() for key in Config.model_fields)
    assert Config(_env_file=example).model_dump() == Config().model_dump()


def test_local_document_links_exist():
    for doc in ROOT.glob('*.md'):
        for target in re.findall(r'\]\(([^)]+)\)', doc.read_text(encoding='utf-8')):
            link = urlsplit(target)
            if link.path and not link.scheme and not link.netloc:
                assert (doc.parent / link.path).exists(), f'{doc.name} -> {target}'


def test_deployment_examples_match_compose_port():
    compose = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
    host_port, container_port = re.search(r'"(?:127\.0\.0\.1:)?(\d+):(\d+)"', compose).groups()
    assert 'TRUST_PROXY=true' in compose
    dockerfile = (ROOT / 'Dockerfile').read_text(encoding='utf-8')
    assert f'EXPOSE {container_port}' in dockerfile
    assert f'http://localhost:{container_port}/health' in dockerfile
    nginx = (ROOT / 'nginx.conf').read_text(encoding='utf-8')
    assert set(re.findall(r'proxy_pass http://127\.0\.0\.1:(\d+)', nginx)) == {host_port}
    for name in ('DEPLOY.md', 'scripts/deploy.sh'):
        assert f'http://127.0.0.1:{host_port}/health' in (ROOT / name).read_text(encoding='utf-8')
    assert f':{host_port}' in (ROOT / 'ios_shortcut.md').read_text(encoding='utf-8')
    assert 'ghcr.io/vliso/x_videonice:latest' in compose
    workflow = (ROOT / '.github/workflows/docker.yml').read_text(encoding='utf-8')
    assert f':{container_port}' in workflow
    assert '/health' in workflow
