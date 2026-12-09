"""Read the local dashboard without credentials or external network access."""
import argparse
import http.client
import json
from urllib.parse import quote, urlencode


def read(path):
    client = http.client.HTTPConnection("127.0.0.1", 18746, timeout=20)
    try:
        client.request("GET", "/api/references/"+path, headers={"X-Local-Dashboard":"view"})
        response = client.getresponse()
        if response.status != 200:
            raise SystemExit(f"本地看板返回 HTTP {response.status}，请检查服务和访问权限")
        return json.load(response)
    finally:
        client.close()


def main():
    parser = argparse.ArgumentParser(description="按需求查找参考视频与拆解证据")
    parser.add_argument("query")
    parser.add_argument("--platform", choices=["douyin","xiaohongshu","bilibili"], default="")
    parser.add_argument("--limit", type=int, choices=range(1,21), default=5)
    args = parser.parse_args()
    try:
        data = read("search?"+urlencode({"q":args.query,"platform":args.platform}))
        data["items"] = data["items"][:args.limit]
        for item in data["items"]:
            detail = read("analysis/"+quote(item["content_id"],safe=""))
            item["dimensions"] = detail["dimensions"] if detail["snapshot_id"] == item["snapshot_id"] else None
        print(json.dumps(data,ensure_ascii=False,indent=2))
    except OSError as error:
        raise SystemExit("无法连接本地看板，请检查 18746 端口和服务状态") from error


if __name__ == "__main__":
    main()
