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


def _listening(result, sound):
    from .reference_listen import VOICE, MUSIC
    for key, labels in (("voice", VOICE), ("music", MUSIC)):
        dim = result[key]
        hits, total = sound[key+"_hits"], sound["windows"]
        spans = [s for s in sound["observations"] if s["label"] in labels.values()]
        names = "、".join(dict.fromkeys(s["label"] for s in spans))
        notes = [f"{s['start']:g}–{s['end']:g} 秒 · {s['label']}，最高置信度 {s['confidence']:.0%}。" for s in spans[:6]]
        noun = "人声" if key=="voice" else "音乐"
        summary = (f"本机模型在 {total} 个重叠时窗中有 {hits} 个识别到{names}。" if hits else
                   f"本机检查了 {total} 个时窗，未检出达到阈值的{noun}线索。混合音轨中仍可能有较弱的{noun}。")
        if spans:
            first, last = spans[0], spans[-1]
            notes.append(f"首个命中窗口从 {first['start']:g} 秒开始，最后一个到 {last['end']:g} 秒。窗口边界只能粗定位声音。")
        if key=="voice":
            profile = sound.get("speech_profile")
            if profile:
                low, mid, high = profile["pitch_hz"]
                summary += (f"说话声较清晰的片段中，估计基频中位数约 {mid} Hz，"
                            f"中间八成落在 {low}–{high} Hz，音量起伏约 {profile['level_span_db']:g} dB。")
                notes.append(f"只统计说话声置信度至少 85%、音乐类低于 15% 的稳定有声片段，共 {profile['blocks']} 个 50 毫秒采样块。"
                             "音量起伏为混音电平第 90 与第 10 百分位的差。多说话人或环境声会影响结果。")
            if sound["quiet"]:
                summary += f"混音中有 {len(sound['quiet'])} 段低音量间隔，是否为口播停顿需核实。"
                notes.extend(f"{a:g}–{b:g} 秒 · 混音音量较低。" for a,b in sound["quiet"][:4])
            if dim["status"]!="verified":
                summary += "无法仅凭分类确定音色、每分钟字数或情绪。"
        else:
            if spans:
                front = any(s["start"] < 3 for s in spans)
                tail = any(s["end"] > sound["duration"]-1 for s in spans)
                notes.append(f"开头三秒{'有' if front else '未见'}音乐类命中，收尾一秒{'有' if tail else '未见'}音乐类命中。"
                             "仅表示窗口相交，无法据此判断配乐是否持续。")
            if dim["status"]!="verified":
                summary += "是否为背景配乐、曲名、热度、情绪和授权范围待核实。"
        notes.append(f"分类阈值 {sound['threshold']:.0%}，时窗有重叠，命中率不能当作时长占比。")
        if dim["status"]=="verified":
            # Preserve independently verified facts and ranking. A classifier
            # can neither confirm a credited title nor invalidate that credit.
            dim["evidence"].extend([summary,*notes])
        else:
            if dim["status"]=="inferred":
                notes.append(dim["summary"])
            dim.update(status="inferred",basis="本机声音分类",summary=summary,evidence=notes)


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
    if report.get("local_sound"):
        _listening(result, report["local_sound"])
    return list(result.values())
