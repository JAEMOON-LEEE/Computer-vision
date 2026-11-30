import { useEffect, useRef, useState } from "react";
import { alertLabels, classLabels, clock, labRequest, validCrop, youtubeReference } from "../lab";
import type { LabAlert, LabFrame, LabSession, SourceKind } from "../lab";
import "./validationLab.css";
import { API_BASE } from "../api";

type Result = LabFrame & { image: string; modelLabel: string };
type RunOptions = { kind: SourceKind; precise: boolean; fps: number; end: number; crop: number[]; modelLabel: string };
type Popup = { id: number; title: string; detail: string; timestamp: number };
const facilitySuspects = new Set(["delineator_broken", "delineator_fallen", "guardrail_abnormal", "manhole_abnormal"]);
const cautionClasses = new Set(["pothole", "debris", "barrier"]);
const detectionColor = (name: string) => facilitySuspects.has(name) ? "#ff4d4d" : cautionClasses.has(name) ? "#ffac33" : "#35e878";

export function ValidationLab() {
  const [kind, setKind] = useState<SourceKind | null>(null);
  const [objectUrl, setObjectUrl] = useState("");
  const [sourceLabel, setSourceLabel] = useState("");
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [youtubeText, setYoutubeText] = useState("");
  const [youtube, setYoutube] = useState<ReturnType<typeof youtubeReference>>(null);
  const [model, setModel] = useState("unified-centerline");
  const [confidence, setConfidence] = useState(.25);
  const [precise, setPrecise] = useState(true);
  const [fps, setFps] = useState(5);
  const [crop, setCrop] = useState([0, 0, 100, 100]);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [phase, setPhase] = useState<"off" | "loading" | "on">("off");
  const [result, setResult] = useState<Result | null>(null);
  const [alerts, setAlerts] = useState<LabAlert[]>([]);
  const [popups, setPopups] = useState<Popup[]>([]);
  const [frames, setFrames] = useState(0);
  const [alertTotal, setAlertTotal] = useState(0);
  const [message, setMessage] = useState("영상이나 사진을 선택한 뒤 원하는 장면에서 모델을 켜세요.");
  const [error, setError] = useState("");
  const [expected, setExpected] = useState("unspecified");
  const [judgment, setJudgment] = useState("unreviewed");
  const [notes, setNotes] = useState("");
  const [saved, setSaved] = useState("");
  const [clientId] = useState(() => {
    try {
      const key = "twinsight-lab-client";
      const existing = sessionStorage.getItem(key);
      if (existing) return existing;
      const id = crypto.randomUUID(); sessionStorage.setItem(key, id); return id;
    } catch { return crypto.randomUUID(); }
  });
  const video = useRef<HTMLVideoElement>(null);
  const image = useRef<HTMLImageElement>(null);
  const generation = useRef(0);
  const active = useRef<LabSession | null>(null);
  const lastSession = useRef<string | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const automaticSeek = useRef(false);
  const captureStarted = useRef(0);
  const currentUrl = useRef("");
  const currentStream = useRef<MediaStream | null>(null);
  const runOptions = useRef<RunOptions | null>(null);
  const alive = useRef(true);
  const popupSequence = useRef(0);
  const popupTimers = useRef(new Map<number, number>());
  const facilityPopupAt = useRef(new Map<string, number>());

  function dismissPopup(id: number) {
    const timeout = popupTimers.current.get(id);
    if (timeout !== undefined) window.clearTimeout(timeout);
    popupTimers.current.delete(id);
    setPopups(current => current.filter(popup => popup.id !== id));
  }

  function showPopup(title: string, detail: string, timestamp: number) {
    const id = ++popupSequence.current;
    setPopups(current => [...current, { id, title, detail, timestamp }]);
    popupTimers.current.set(id, window.setTimeout(() => dismissPopup(id), 8000));
  }

  function stopModel(note = "모델 OFF · 영상 재생은 직접 조작할 수 있습니다.") {
    generation.current += 1;
    window.clearTimeout(timer.current);
    const previous = active.current;
    active.current = null;
    if (alive.current) { setPhase("off"); if (note) setMessage(note); }
    if (previous) void labRequest(`sessions/${previous.session_id}/stop`, {}).catch(() => undefined);
  }

  useEffect(() => {
    alive.current = true;
    const previousTitle = document.title;
    document.title = "TwinSight 영상 검증";
    const release = () => { if (active.current) navigator.sendBeacon(`${API_BASE}/lab/sessions/${active.current.session_id}/stop`); };
    window.addEventListener("pagehide", release);
    return () => {
      window.removeEventListener("pagehide", release);
      document.title = previousTitle;
      alive.current = false;
      popupTimers.current.forEach(timeout => window.clearTimeout(timeout));
      popupTimers.current.clear();
      stopModel("");
      currentStream.current?.getTracks().forEach(track => track.stop());
      if (currentUrl.current) URL.revokeObjectURL(currentUrl.current);
    };
  }, []);

  useEffect(() => {
    if (video.current) {
      video.current.srcObject = kind === "screen" ? stream : null;
      if (kind === "screen" && stream) void video.current.play().catch(() => undefined);
    }
  }, [kind, stream, objectUrl]);

  function clearSource() {
    stopModel("");
    currentStream.current?.getTracks().forEach(track => track.stop());
    currentStream.current = null;
    setStream(null);
    if (currentUrl.current) URL.revokeObjectURL(currentUrl.current);
    currentUrl.current = "";
    setResult(null); setAlerts([]); setFrames(0); setAlertTotal(0); setSaved(""); setError("");
    popupTimers.current.forEach(timeout => window.clearTimeout(timeout));
    popupTimers.current.clear(); facilityPopupAt.current.clear(); setPopups([]);
    lastSession.current = null;
    setStart(""); setEnd("");
    setCrop([0, 0, 100, 100]);
  }

  function chooseFile(file?: File) {
    if (!file) return;
    if (!file.type.startsWith("video/") && !file.type.startsWith("image/")) { setError("영상 또는 이미지 파일을 선택해 주세요."); return; }
    clearSource();
    const url = URL.createObjectURL(file);
    currentUrl.current = url; setObjectUrl(url); setSourceLabel(file.name);
    setKind(file.type.startsWith("image/") ? "image" : "video");
    setMessage("준비되었습니다. 사고 전 3초 이상을 포함해 모델을 켜세요. 사진은 객체 검출만 확인합니다.");
  }

  async function connectScreen() {
    try {
      if (!navigator.mediaDevices?.getDisplayMedia) throw new Error("화면 공유는 Chrome/Edge의 localhost 또는 HTTPS에서 이용해 주세요.");
      const chosen = await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 10 }, audio: false });
      clearSource();
      currentStream.current = chosen; setStream(chosen); setKind("screen"); setObjectUrl("");
      setSourceLabel(chosen.getVideoTracks()[0].label || "사용자가 공유한 화면");
      captureStarted.current = performance.now();
      chosen.getVideoTracks()[0].onended = () => { stopModel("화면 공유가 종료되어 모델을 껐습니다."); setStream(null); setKind(null); };
      setMessage("공유 화면 연결 완료. 재생·일시정지·장면 전환 후에는 모델 OFF → ON으로 추적 이력을 초기화해 주세요.");
    } catch (e) { setError(e instanceof Error ? e.message : "화면 공유를 연결하지 못했습니다."); }
  }

  async function seekTo(time: number) {
    const element = video.current;
    if (!element || Math.abs(element.currentTime-time) < .001) return;
    automaticSeek.current = true;
    try {
      await new Promise<void>((resolve, reject) => {
        const deadline = window.setTimeout(() => { cleanup(); reject(new Error("영상 위치 이동 시간이 초과되었습니다.")); }, 5000);
        const finish = () => { cleanup(); resolve(); };
        const cleanup = () => { window.clearTimeout(deadline); element.removeEventListener("seeked", finish); };
        element.addEventListener("seeked", finish, { once: true });
        element.currentTime = time;
      });
    } finally { automaticSeek.current = false; }
  }

  function snapshot(roi: number[]) {
    const source = kind === "image" ? image.current : video.current;
    if (!source) throw new Error("입력 화면이 없습니다.");
    const width = source instanceof HTMLVideoElement ? source.videoWidth : source.naturalWidth;
    const height = source instanceof HTMLVideoElement ? source.videoHeight : source.naturalHeight;
    if (!width || !height) throw new Error("영상·이미지 로딩이 끝난 뒤 다시 시도해 주세요.");
    const [x, y, w, h] = roi.map((value, index) => value/100 * (index%2 === 0 ? width : height));
    const scale = Math.min(1, 1280/Math.max(w, h));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(w*scale)); canvas.height = Math.max(1, Math.round(h*scale));
    canvas.getContext("2d")!.drawImage(source, x, y, w, h, 0, 0, canvas.width, canvas.height);
    return { image: canvas.toDataURL("image/jpeg", .88), timestamp: kind === "screen" ? (performance.now()-captureStarted.current)/1000 : kind === "image" ? 0 : video.current!.currentTime };
  }

  async function startModel(single = false) {
    if (!kind || phase !== "off") return;
    if (!validCrop(crop)) { setError("분석 영역은 X+너비, Y+높이가 100% 안에 들어가야 합니다."); return; }
    setError(""); setSaved(""); setPhase("loading");
    const token = ++generation.current;
    const options: RunOptions = { kind, precise: !single && kind === "video" && precise, fps, crop: [...crop],
      end: kind === "video" ? Math.min(end === "" ? Infinity : Number(end), video.current?.duration || Infinity) : Infinity,
      modelLabel: model === "unified-centerline" ? "최신 통합 모델" : "주간 포트홀·낙하물 모델" };
    runOptions.current = options;
    let session: LabSession | null = null;
    try {
      if (options.precise) {
        video.current!.pause();
        await seekTo(start === "" ? video.current!.currentTime : Number(start));
        if (options.end <= video.current!.currentTime) throw new Error("구간 끝은 시작보다 뒤여야 합니다.");
      }
      session = await labRequest<LabSession>("sessions", { model, confidence, source_kind: single ? "image" : kind,
        source_label: sourceLabel, reference_url: youtube?.url || "", fixed_camera: false, crop_percent: crop,
        simulation_collision_policy: false,
        real_incident_scene: false,
        client_id: clientId, sampling_fps: fps, sampling_mode: single || kind === "image" ? "single" : options.precise ? "source_clock_steps" : "realtime" });
      if (token !== generation.current || !alive.current) { await labRequest(`sessions/${session.session_id}/stop`, {}); return; }
      active.current = session; lastSession.current = session.session_id; setPhase("on");
      setFrames(0); setAlerts([]); setAlertTotal(0);
      facilityPopupAt.current.clear();
      setMessage(single || kind === "image" ? "한 장 객체 검출 · 사진만으로 사고 여부를 판정하지 않습니다." : options.precise ? "정밀 구간 분석 · 처리 속도와 무관하게 원본 시각으로 순서대로 검사합니다." : "재생 화면을 분석 중입니다. 사고 전후 연속 장면을 유지해 주세요.");
      const iterate = async () => {
        if (token !== generation.current || !active.current) return;
        try {
          const begun = performance.now();
          const shot = snapshot(options.crop);
          const frame = await labRequest<LabFrame>(`sessions/${session!.session_id}/frames`, { image_b64: shot.image, timestamp: shot.timestamp, request_id: `${token}-${shot.timestamp}` });
          if (token !== generation.current || !alive.current) return;
          setResult({ ...frame, image: shot.image, modelLabel: options.modelLabel });
          setFrames(value => value+1);
          if (frame.alerts.length) {
            setAlerts(value => [...frame.alerts, ...value].slice(0, 50)); setAlertTotal(value => value+frame.alerts.length);
            frame.alerts.forEach(alert => showPopup(alertLabels[alert.type] || alert.type, alert.message || "원본 영상을 확인해 주세요.", alert.timestamp));
          }
          const now = performance.now();
          for (const name of new Set(frame.detections.map(d => d.class_name))) {
            if (!facilitySuspects.has(name) && !((single || options.kind === "image") && (name === "pothole" || name === "debris"))) continue;
            const last = facilityPopupAt.current.get(name);
            if (last !== undefined && now - last < 15000) continue;
            facilityPopupAt.current.set(name, now);
            showPopup(`${classLabels[name] || name} 검출 의심`, "단일 프레임 검출입니다. 원본 영상과 정상 상태를 확인해 주세요.", frame.timestamp);
          }
          if (single || options.kind === "image") { stopModel("한 장 검출 완료 · 모델 OFF"); return; }
          if (options.precise) {
            const next = shot.timestamp+1/options.fps;
            if (next > options.end || next >= video.current!.duration-.02) { stopModel("지정 구간 분석 완료 · 모델 OFF"); return; }
            await seekTo(next);
          } else if (options.kind === "video" && (video.current!.paused || video.current!.ended)) {
            stopModel("재생이 멈춰 모델을 껐습니다. 다음 구간에서 다시 켜세요."); return;
          }
          if (token === generation.current) timer.current = window.setTimeout(() => void iterate(), options.precise ? 0 : Math.max(0, 1000/options.fps-(performance.now()-begun)));
        } catch (e) {
          if (token !== generation.current) return;
          stopModel(""); setError(e instanceof Error ? e.message : "분석 중 오류가 발생했습니다.");
        }
      };
      void iterate();
    } catch (e) {
      if (token === generation.current) { stopModel(""); setError(e instanceof Error ? e.message : "모델을 시작하지 못했습니다."); }
      else if (session) void labRequest(`sessions/${session.session_id}/stop`, {}).catch(() => undefined);
    }
  }

  async function saveReport() {
    if (!lastSession.current) return;
    try {
      const savedReport = await labRequest<{ path: string }>(`sessions/${lastSession.current}/report`, { expected_case: expected, judgment, notes });
      setSaved(savedReport.path); setError("");
    } catch (e) { setError(e instanceof Error ? e.message : "결과 저장 실패"); }
  }

  async function loadDemo(name: string) {
    try {
      const response = await fetch(`/demo/${name}.jpg`);
      if (!response.ok) throw new Error("가상 사례 파일을 찾지 못했습니다.");
      chooseFile(new File([await response.blob()], `${name}.jpg`, {type: "image/jpeg"}));
    } catch (e) { setError(e instanceof Error ? e.message : "가상 사례를 열지 못했습니다."); }
  }

  const locked = phase !== "off";
  return <main className="validation-lab">
    <div className="lab-popups" aria-live="polite" aria-relevant="additions">
      {popups.map(popup => <div className="lab-popup" key={popup.id}>
        <span className="lab-popup-icon" aria-hidden="true">!</span>
        <div className="lab-popup-body"><strong>{popup.title}</strong><p>{popup.detail}</p><small>영상 시각 {clock(popup.timestamp)}</small></div>
        <button type="button" aria-label={`${popup.title} 알림 닫기`} onClick={() => dismissPopup(popup.id)}>×</button>
      </div>)}
    </div>
    <div className="lab-heading"><div><span className="lab-eyebrow">MANUAL VALIDATION</span><h1>원하는 장면에서 모델 확인</h1><p>도로 위험 사례를 불러와 모델의 검출 결과를 확인하세요.</p></div><span className={`lab-state ${phase}`}>{phase === "on" ? "● 모델 ON" : phase === "loading" ? "모델 준비 중…" : "○ 모델 OFF"}</span></div>
    <div className="lab-method"><strong>사례 확인용 실험실</strong><span>사진은 단일 프레임 검출입니다. 선택한 장면의 결과는 실제 CCTV 정확도가 아닙니다.</span></div>
    <section className="lab-youtube lab-card"><div className="lab-section-title"><h2>1. 영상 준비</h2><span>유튜브는 공식 플레이어로 참고 재생</span></div>
      <p className="lab-footnote">차량 없는 가상 사례: 각 버튼은 Unity 촬영본의 정지 이미지 1장을 불러옵니다. 연속 영상은 아닙니다.</p>
      <div className="lab-source-actions">{[["pothole", "포트홀"], ["debris", "낙하물"], ["delineator", "유도봉"], ["guardrail", "가드레일"], ["manhole", "맨홀"]].map(([id, label]) => <button key={id} onClick={() => void loadDemo(id)}>{label} 가상 사진</button>)}</div>
      <p className="lab-footnote">실제 사례 참고: <a href="https://www.youtube.com/watch?v=zD0v5DLQNmo" target="_blank" rel="noreferrer">포트홀 · KBS</a> · <a href="https://www.ytn.co.kr/_ln/0134_202311061825132399" target="_blank" rel="noreferrer">낙하물 · YTN</a> · <a href="https://www.youtube.com/watch?v=kKEKAFM-gQk" target="_blank" rel="noreferrer">유도봉 · 광주MBC</a> · <a href="https://www.youtube.com/watch?v=7XC5tebRHCU" target="_blank" rel="noreferrer">가드레일 사고 보도 · MBN</a> · <a href="https://www.wafb.com/2025/08/07/video-shows-mysteriously-shifting-manhole-cover-near-baton-rouge-school/" target="_blank" rel="noreferrer">맨홀 · WAFB</a>. 원본 페이지에서 재생한 뒤 화면 연결로 확인하세요. 보도 영상에 사고 장면이 포함될 수 있습니다.</p>
      <div className="lab-url"><input aria-label="유튜브 주소" placeholder="https://www.youtube.com/watch?v=..." value={youtubeText} onChange={e => setYoutubeText(e.target.value)} /><button onClick={() => { const parsed = youtubeReference(youtubeText); if (!parsed) setError("올바른 유튜브 영상 주소를 입력해 주세요."); else { if (kind === "screen") stopModel("참고 영상을 바꿔 모델을 껐습니다. 새 장면에서 다시 켜세요."); setYoutube(parsed); setError(""); } }}>유튜브 열기</button></div>
      {youtube && <div className="lab-youtube-player"><iframe title="YouTube 참고 영상" src={`https://www.youtube-nocookie.com/embed/${youtube.id}?start=${youtube.start}&rel=0`} allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" allowFullScreen referrerPolicy="strict-origin-when-cross-origin" /><a href={youtube.url} target="_blank" rel="noreferrer">별도 탭에서 재생 ↗</a><button onClick={() => { if (kind === "screen") stopModel(); setYoutube(null); }}>참고 영상 닫기</button></div>}
      <div className="lab-source-actions"><label className="lab-file-button">영상·사진 파일 선택<input type="file" accept="video/*,image/*" aria-label="영상 또는 사진 파일" onChange={e => { chooseFile(e.target.files?.[0]); e.currentTarget.value = ""; }} /></label><button onClick={() => void connectScreen()}>화면 연결</button>{kind === "screen" && <button onClick={() => { clearSource(); setKind(null); setSourceLabel(""); setMessage("화면 연결 해제 · 모델 OFF"); }}>화면 연결 해제</button>}<span>분석할 권한이 있는 화면·파일을 선택하세요. 화면 공유 선택창은 직접 조작해야 합니다.</span></div>
    </section>
    <div className="lab-columns"><section className="lab-card"><div className="lab-section-title"><h2>2. 입력 화면</h2><span>{kind === "screen" ? "공유 시각 · 사례 확인 전용" : kind === "image" ? "사진 · 객체 검출" : "영상 · 원본 재생 시각"}</span></div>
      <div className="lab-media">{kind === "image" ? <img ref={image} src={objectUrl} alt="선택한 분석 이미지" /> : kind ? <video ref={video} src={kind === "video" ? objectUrl : undefined} controls={kind === "video"} muted playsInline onSeeking={() => { if (active.current && !automaticSeek.current) stopModel("영상 위치가 바뀌어 모델 OFF · 새 구간에서 다시 켜세요."); }} onPlay={() => { if (active.current && kind === "video" && runOptions.current?.precise) stopModel("수동 재생을 시작해 정밀 검사를 껐습니다."); }} onPause={() => { if (active.current && kind === "video" && !runOptions.current?.precise) stopModel("영상 일시정지 · 모델 OFF"); }} /> : <div className="lab-empty"><span>▶</span><strong>분석할 화면을 연결하세요</strong><p>파일을 선택하거나, 재생 중인 탭·창을 공유할 수 있습니다.</p></div>}</div><p className="lab-source-name">{sourceLabel || "입력 없음"}</p>
      <div className="lab-settings"><label>모델<select value={model} disabled={locked} onChange={e => setModel(e.target.value)}><option value="unified-centerline">최신 통합 모델 · 도로 위험 + 시설물</option><option value="road-hazards-day">주간 포트홀·낙하물 전용 모델</option></select></label><label>검출 신뢰도<input type="number" min="0.05" max="0.95" step="0.05" value={confidence} disabled={locked} onChange={e => setConfidence(Number(e.target.value))} /></label><label>초당 검사 수<select value={fps} disabled={locked} onChange={e => setFps(Number(e.target.value))}><option value="2">2장 · 객체 확인</option><option value="5">5장</option><option value="8">8장</option></select></label></div>
      <p className="lab-footnote">두 모델은 주간 가상 도시 데이터로 학습했습니다. 실제 CCTV 성능과 가림 대응은 검증되지 않았습니다. 통합 모델의 시설물 결과는 단일 프레임 검출이며 정상 기준 비교나 고장 확정이 아닙니다. 도로 전용 모델은 시설물을 검출하지 않습니다.</p>
      {kind === "video" && <div className="lab-precision"><label className="lab-check"><input type="checkbox" checked={precise} disabled={locked} onChange={e => setPrecise(e.target.checked)} />정밀 구간 검사 · 원본 시간을 따라 한 장씩 진행</label><div className="lab-range"><label>시작(초)<input type="number" min="0" step="0.2" placeholder="현재 위치" disabled={locked} value={start} onChange={e => setStart(e.target.value)} /></label><label>끝(초)<input type="number" min="0" step="0.2" placeholder="영상 끝" disabled={locked} value={end} onChange={e => setEnd(e.target.value)} /></label></div></div>}
      <details className="lab-roi"><summary>분석 영역 설정 · 영상 바깥·자막 제외</summary><div className="lab-crop">{["X(%)", "Y(%)", "너비(%)", "높이(%)"].map((label, index) => <label key={label}>{label}<input type="number" min="0" max="100" value={crop[index]} disabled={locked} onChange={e => setCrop(value => value.map((v, i) => i === index ? Number(e.target.value) : v))} /></label>)}</div><p>선택한 영역을 전체 입력으로 분석합니다. Unity 전용 원거리 영역·정지선 좌표는 적용하지 않습니다.</p></details>
      <div className="lab-model-actions"><button className={phase === "on" ? "lab-off" : "lab-primary"} disabled={!kind || phase === "loading"} onClick={() => phase === "on" ? stopModel() : void startModel()}>{phase === "on" ? "모델 끄기" : phase === "loading" ? "모델 불러오는 중…" : "모델 켜기"}</button><button disabled={!kind || locked} onClick={() => void startModel(true)}>현재 한 장만 검사</button><button disabled={phase !== "loading"} onClick={() => stopModel("시작 요청 취소 · 모델 OFF")}>시작 취소</button></div>
    </section>
    <section className="lab-card"><div className="lab-section-title"><h2>3. 인식 결과</h2><span>{result ? `${result.modelLabel} · ${clock(result.timestamp)}` : "분석한 프레임에만 표시"}</span></div>
      <div className="lab-result">{result ? <svg viewBox={`0 0 ${result.width} ${result.height}`} role="img" aria-label="모델 검출 결과"><image href={result.image} width={result.width} height={result.height} />{result.detections.map((d, index) => { const [x1, y1, x2, y2] = d.bbox_xyxy; const color = detectionColor(d.class_name); const fontSize = Math.max(20, result.width/45); return <g key={index}><rect x={x1} y={y1} width={x2-x1} height={y2-y1} fill="none" stroke={color} strokeWidth={Math.max(3, result.width/350)} /><text x={x1} y={Math.max(fontSize + 2, y1-6)} fill={color} stroke="#111" strokeWidth="3" paintOrder="stroke" fontWeight="700" fontSize={fontSize}>{classLabels[d.class_name] || d.class_name} {Math.round(d.confidence*100)}%</text></g>; })}</svg> : <div className="lab-empty"><span>⌖</span><strong>모델을 켜면 결과가 표시됩니다</strong><p>처리한 원본 프레임 위에 검출 박스를 표시합니다.</p></div>}</div>
      <p className="lab-color-legend"><span className="lab-color-normal">● 정상</span><span className="lab-color-caution">● 주의 · 포트홀/낙하물</span><span className="lab-color-abnormal">● 이상 · 시설물 파손/이탈</span></p>
      <div className="lab-stats"><div><span>검사 프레임</span><strong>{frames}</strong></div><div><span>현재 객체</span><strong>{result?.detections.length || 0}</strong></div><div><span>의심 경고</span><strong>{alertTotal}</strong></div><div><span>추론 시간</span><strong>{result ? `${Math.round(result.inference_ms)}ms` : "—"}</strong></div></div>
      <div className="lab-detections">{result?.detections.map((d, index) => <span key={index}>{classLabels[d.class_name] || d.class_name} · {Math.round(d.confidence*100)}%</span>)}</div>
      <h3>경고 기록</h3><div className="lab-alerts">{alerts.length ? alerts.map((a, index) => <div key={index}><strong>{alertLabels[a.type] || a.type}</strong><time>{clock(a.timestamp)}</time><p>모델이 관측한 의심 상황입니다. 원본 영상과 함께 확인하세요.</p></div>) : <p>현재 경고가 없습니다. 경고 0건이 정상 장면이나 사고 없음의 증명은 아닙니다.</p>}</div>
    </section></div>
    <div className="lab-notice" role="status">{message}</div>{error && <div className="lab-error" role="alert">{error}</div>}
    <section className="lab-card lab-review"><div className="lab-section-title"><h2>4. 직접 판정하고 결과 보관</h2><span>입력 프레임은 서버에 저장하지 않습니다</span></div><div className="lab-review-fields"><label>확인할 상황<select value={expected} onChange={e => setExpected(e.target.value)}>{[["unspecified", "미지정"], ["normal", "정상 대기·주행"], ["pothole", "포트홀"], ["debris", "낙하물"], ["delineator", "시선유도봉"], ["guardrail", "가드레일"], ["manhole", "맨홀"]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label><label>직접 확인 결과<select value={judgment} onChange={e => setJudgment(e.target.value)}>{[["unreviewed", "아직 미검토"], ["detected", "원하는 대상·상황을 인식함"], ["missed", "놓친 대상·상황이 있음"], ["false_alarm", "오탐·불필요한 경고"], ["normal", "정상 장면 확인"]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label><label>메모<textarea value={notes} onChange={e => setNotes(e.target.value)} placeholder="대상 시각, 가림·조명·자막 여부 등을 적어 주세요." /></label></div><button onClick={() => void saveReport()} disabled={!lastSession.current}>결과를 D드라이브에 저장</button>{saved && <p className="lab-saved">저장 완료: <code>{saved}</code></p>}<p className="lab-footnote">경고가 없더라도 정상이라고 단정할 수 없습니다. 시설물 이상은 원본 영상과 정상 기준을 함께 확인해 주세요.</p></section>
  </main>;
}
