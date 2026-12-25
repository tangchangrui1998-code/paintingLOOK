"""Local, empty workbench with synthetic evidence for test_domestic.cjs."""
from contextlib import redirect_stdout
import io
import json

from backend import domestic, pipeline
from backend.common import write
from tests.test_workflow import sandbox


if __name__ == "__main__":
    with sandbox() as (server, _):
        note = {"platform": "小红书", "url": "https://www.xiaohongshu.com/explore/abc123",
                "title": "字幕返工", "excerpt": "如何检查批量字幕？", "metrics": {"likes": 2}}
        idea = dict(name="字幕服务", topic="校对", target="批量剪辑", test="字幕校对会带来付款",
                    risk="手动就能做", stop="一周无付款", stage="值得验证", links=[note["url"]])
        write(server.root / "intel/ideas.json", json.dumps([idea]))
        with redirect_stdout(io.StringIO()):
            pipeline.execute("ingest", server.root, records=[domestic.normalize(note)])
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
