"""Mac acceptance check. Original computer-read speech only. No playback or external requests."""
import base64
import json
import os
import re
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intelligence import reference_watch, service, store
from tests.test_reference_vision import VisionTest, images, transport


def verify():
    case = VisionTest("test_watch_evidence_is_required_and_idempotent")
    ffmpeg = os.environ.get("INTEL_FFMPEG", "ffmpeg")
    system = {k: os.environ[k] for k in ("PATH","HOME","TMPDIR","USER","LANG") if k in os.environ}
    case.setUp()
    try:
        os.environ.update(system)
        directory = Path(case.tmp.name)
        spoken, clip = directory/"spoken.aiff", directory/"speaking.mp4"
        subprocess.run(["/usr/bin/say","-v","Samantha","-o",str(spoken),
            "A rabbit is holding a cup of water. Can you guess what the next animal will bring? "
            "Please look at the picture and tell me what you can see."], check=True)
        subprocess.run([ffmpeg,"-nostdin","-loglevel","error","-f","lavfi","-i","color=c=blue:size=192x108:rate=8",
                        "-i",str(spoken),"-c:v","libx264","-c:a","aac","-shortest",str(clip)],check=True)
        # Use the generated fixture's measured duration. No user video is substituted.
        info=subprocess.check_output(["/usr/bin/afinfo",str(spoken)],text=True)
        duration=float(re.search(r"estimated duration:\s*([.0-9]+)",info)[1])
        assert 2<duration<14
        frames=images(int(duration*2)+1)
        if duration-frames[-1]["at"]>.4:
            frames.append(dict(images()[len(frames)%2],at=round(duration-.05,3)))
        def browser(db,**job):
            return dict(state="success",duration=duration,frames=frames)
        report=reference_watch.start(case.db,case.data,send=browser,transport=transport,background=False)
        assert report["vision"]["state"]=="success"
        keys={r:secrets.token_hex() for r in service.ROLES}
        server=service.LocalServer(("127.0.0.1",0),case.db,keys)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            cid=case.data["content_id"]
            def call(path,payload=None):
                req=Request(f"http://127.0.0.1:{server.server_port}/api/references/"+path,
                         headers={"Authorization":"Bearer "+keys["editor" if payload else "viewer"],"Content-Type":"application/json"},
                         data=store.pack(payload).encode() if payload else None)
                with urlopen(req,timeout=200) as res:
                    return json.load(res)
            for file in (clip,spoken):
                data=dict(content_id=cid,snapshot_id=report["snapshot_id"],watch_id=report["vision"]["id"],
                          extension=file.suffix[1:],same_edition=True,file=base64.b64encode(file.read_bytes()).decode())
                result=call("sound",data)
                read=call("analysis/"+cid)
                assert result==read==call("sound",data)
                sound=read["vision"]["local_sound"]
                assert sound["first"]==0 and abs(sound["duration"]-sound["last"])<=.001
                assert sound["voice_hits"]>sound["windows"]/2 and sound["music_hits"]==0
                assert sound["speech_profile"]["blocks"] >= 20 and "基频中位数" in str(read["dimensions"])
                assert "sound_identity" not in str(read) and data["file"][:100] not in str(read)
                assert read["vision"]["calls"]==1
                print(file.suffix,{k:sound[k] for k in ("duration","windows","first","last","voice_hits","music_hits","quiet","speech_profile")},flush=True)
        finally:
            server.shutdown()
            server.server_close()
    finally:
        case.doCleanups()


if __name__=="__main__":
    verify()
