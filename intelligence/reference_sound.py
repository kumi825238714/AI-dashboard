"""Join existing caption timing and credited metadata, without reading a media stream."""
import re

from . import reference_analysis


def summarize(data, duration):
    """Only accept credited webpage text and numeric caption counts."""
    if not isinstance(data,dict) or type(data.get("version")) is not int or data.get("version")!=1:
        return {}
    out={}
    if data.get("clock")=="player":
        out["clock"]="player"
    label=data.get("credit")
    if (isinstance(label,str) and 1<=len(label.strip())<=120
            and not re.search(r"https?:|www\.|[\x00-\x1f]|扫码|登录|验证码|授权码",label,re.I)):
        out["credit"]=label.strip()
    caps=data.get("captions")
    if (isinstance(caps,dict) and set(caps)=={"han","words","gaps"}
            and all(type(n) is int and 0<=n<=duration*35 for n in caps.values())
            and caps["han"]+caps["words"]>0):
        out["captions"]=caps
    return out


def _voice(captions,duration):
    rate=[]
    if captions["han"]:rate.append(f"{round(captions['han']*60/duration)} 个汉字")
    if captions["words"]:rate.append(f"{round(captions['words']*60/duration)} 个英文单词")
    return dict(key="voice",label="配音",status="inferred",basis="字幕节奏",
                summary=f"全片字幕每分钟约呈现{'、'.join(rate)}，有 {captions['gaps']} 处间隔达到 0.35 秒。实际发音速度、音色、情绪和停顿暂无数据。",
                evidence=["视频页当前展示的字幕轨，仅统计字词数和提示间隔。"],
                advice="对照字幕空档检查观众是否有跟读时间。发音速度和停顿需独立核验。")


def visual_captions(report):
    """Summarize the pace of sampled visual examples. Never infer a speaking rate."""
    frames={}
    for section in report.get("segments",[]):
        for frame in section.get("readings",[]):
            frames.setdefault(frame["at"],frame.get("caption"))
    new=[(t,n) for t,n in frames.items() if n and sum(n)]
    if not new:
        return None
    evidence=[f"{t:g} 秒 · 画面出现新讲解文字或口语示例，约 {n[0]} 个汉字、{n[1]} 个英文单词。" for t,n in new[:6]]
    elapsed=[b[0]-a[0] for a,b in zip(new,new[1:])]
    spacing=f"相邻更新平均间隔约 {sum(elapsed)/len(elapsed):.1f} 秒。" if elapsed else ""
    shortest=min(elapsed) if elapsed else None
    advice="检验口语示例后是否留足学生跟读或作答的时间。"
    if shortest:
        i=elapsed.index(shortest)
        advice=f"优先复核 {new[i][0]:g}–{new[i+1][0]:g} 秒的快速换句，确认学生能否在下一句出现前读完。"
    return dict(key="voice",label="配音",status="inferred",basis="画面字幕线索",
                summary=f"采样画面中识别到 {len(new)} 次讲解文字或口语示例出现。{spacing}这是屏幕信息节奏，实际语速、音色、情绪与停顿待核验。",
                evidence=evidence,advice=advice)


def dimensions(c, cid, report):
    """Join late corroboration at read time, never treat visual-model prose as audio evidence."""
    result={d["key"]:dict(d) for d in report["dimensions"]}
    annotations=report.get("annotations") or {}
    row,tables=reference_analysis._load(c,cid)
    verified={}
    def add(key,summary,*evidence,basis):
        verified[key]=dict(key=key,label=reference_analysis.DIMENSIONS[key][0],status="verified",
            summary=summary,evidence=list(evidence),basis=basis,
            advice=reference_analysis.DIMENSIONS[key][1])
    reference_analysis._audio(c,row,tables,add)
    for key in ("voice","music"):
        if key in verified:
            result[key]=verified[key]
        else:
            label,advice=reference_analysis.DIMENSIONS[key]
            result[key]=dict(key=key,label=label,status="missing",summary=reference_analysis.UNAVAILABLE[key],evidence=[],advice=advice)
    if "voice" not in verified and annotations.get("captions"):
        result["voice"]=_voice(annotations["captions"],report["duration"])
    elif "voice" not in verified:
        result["voice"]=visual_captions(report) or result["voice"]
    if "music" not in verified and annotations.get("credit"):
        result["music"].update(status="verified",basis="网页标注",
            summary=f"作品页标注「{annotations['credit']}」。该标注不一定是正式曲名。平台热度、情绪、适用场景及授权范围暂无可靠资料。",
            evidence=["本次观片时作品页可见的曲目栏。原声标签不代表可商用。"])
    return list(result.values())
