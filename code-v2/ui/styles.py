"""Pale glass surfaces and softly lit orbits for the workbench."""

BRAND_CSS = """
.brand-mark {
    position: relative;
    display: block;
    width: 27px;
    height: 27px;
    flex: 0 0 27px;
    border-radius: 50%;
    background: var(--brand-mark-surface, #ecf7ff);
    color: var(--brand-mark-ink, #111e31);
}
.brand-mark::before {
    content: "";
    position: absolute;
    inset: 7px 5px;
    border: 1.7px solid currentColor;
    border-radius: 50%;
    transform: rotate(-34deg);
}
.brand-mark::after {
    content: "";
    position: absolute;
    top: 6px;
    right: 6px;
    width: 4px;
    height: 4px;
    background: currentColor;
    border-radius: 50%;
    box-shadow: 0 0 0 1.5px var(--brand-mark-surface, #ecf7ff);
}
"""

CSS = "<style>" + BRAND_CSS + """
:root {
    color-scheme: light;
    --studio-ground: #f4f8ff;
    --studio-sheet: #f5f9ffe8;
    --studio-input: #ffffffd9;
    --studio-line: #516da434;
    --studio-glass-edge: #ffffffeb;
    --studio-ink: #172e4b;
    --studio-muted: #4e6380;
    --studio-blue: #2854b8;
    --studio-cyan: #347dc7;
    --studio-highlight: #b87820;
    --studio-tint: #e0eafead;
    --studio-glow: #75a4ff5c;
    --studio-shadow: #3d62961c;
    --studio-halo-blue: #aec7f8a3;
    --studio-halo-ice: #bce9f0a8;
    --studio-halo-gold: #ffe8aa66;
    --studio-orbit-wire: #527aba60;
    --studio-body: "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
    --studio-mono: "IBM Plex Mono", "SFMono-Regular", ui-monospace, monospace;
}
html, body { overflow-x: clip; }
[data-testid="stAppViewContainer"] {
    background:
        radial-gradient(ellipse at 75% 9%, var(--studio-halo-blue), transparent 47%),
        radial-gradient(ellipse at 95% 62%, var(--studio-halo-ice), transparent 43%),
        radial-gradient(ellipse at 54% 94%, var(--studio-halo-gold), transparent 49%),
        var(--studio-ground);
    color: var(--studio-ink);
}
[data-testid="stHeader"] {
    background: transparent;
    color: var(--studio-ink);
}
[data-testid="stMainBlockContainer"] {
    max-width: 1550px;
    padding: 3rem clamp(16px, 3.2vw, 56px) 36px;
}
[data-testid="stAppViewContainer"] :is(a, button, summary, textarea, input, [role="tab"]):focus-visible {
    outline: 2px solid var(--studio-cyan);
    outline-offset: 3px;
}
[data-testid="stDeployButton"], [data-testid="stAppDeployButton"] { display: none; }

.workbench-masthead {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    min-height: 46px;
    padding: 5px 5px 10px;
}
.workbench-brand { display: flex; align-items: center; gap: 12px; min-width: 0; }
.workbench-masthead h1 {
    margin: 0;
    padding: 0;
    color: var(--studio-ink);
    font: 650 17px/1.25 var(--studio-body);
}
.workbench-brand .brand-mark {
    --brand-mark-ink: var(--studio-blue);
    --brand-mark-surface: #e6efff;
}
.workbench-location {
    border-inline-start: 1px solid var(--studio-line);
    padding-inline-start: 12px;
}
.workbench-location, .workbench-mode { color: var(--studio-muted); font: 12px/1.4 var(--studio-body); white-space: nowrap; }

.st-key-workbench_layout {
    container: workbench / inline-size;
    background: linear-gradient(145deg, var(--studio-input), var(--studio-sheet));
    border: 1px solid var(--studio-glass-edge);
    border-radius: 21px;
    box-shadow: 0 16px 46px var(--studio-shadow), inset 0 0 0 1px var(--studio-line);
    -webkit-backdrop-filter: blur(18px) saturate(138%);
    backdrop-filter: blur(18px) saturate(138%);
}
[data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-workbench_stage):has(> [data-testid="stColumn"] .st-key-workbench_chat) {
    display: grid;
    grid-template-columns: minmax(0, 22fr) minmax(0, 50fr) minmax(0, 28fr);
    gap: 0;
    align-items: stretch;
}
[data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-workbench_stage):has(> [data-testid="stColumn"] .st-key-workbench_chat) > [data-testid="stColumn"] {
    width: 100% !important;
    min-width: 0 !important;
}
.st-key-workbench_stage, .st-key-workbench_chat, .st-key-workbench_thought { min-width: 0; }
.st-key-workbench_stage { padding: 24px clamp(10px, 1vw, 17px) 18px; }
.st-key-workbench_chat {
    padding: 20px clamp(20px, 2.55vw, 40px) 24px;
    border-inline: 1px solid var(--studio-line);
}
.st-key-workbench_thought { padding: 24px clamp(13px, 1.55vw, 23px) 18px; }
.workbench-panel-title h2 {
    margin: 0;
    padding: 0;
    color: var(--studio-ink);
    font: 650 15px/1.4 var(--studio-body);
}

.stage-journey { list-style: none; margin: 17px 0 6px; padding: 0; }
.stage-journey li {
    display: flex;
    align-items: center;
    gap: 11px;
    min-height: 39px;
    border-inline-start: 2px solid transparent;
    padding: 6px 9px;
    color: var(--studio-muted);
    font: 14px/1.4 var(--studio-body);
}
.stage-journey li[aria-current="step"] {
    border-color: var(--studio-blue);
    color: var(--studio-blue);
    background: var(--studio-tint);
    font-weight: 650;
}
.stage-journey span { color: var(--studio-blue); font: 12px/1 var(--studio-mono); }
.stage-checklist { list-style: none; margin: 0; padding: 2px 0; }
.stage-checklist li { display: flex; gap: 7px; padding: 5px 0; color: var(--studio-muted); font: 13px/1.55 var(--studio-body); }
.criterion-icon { flex: 0 0 14px; text-align: center; }
.is-met .criterion-icon { color: var(--studio-cyan); }
.workbench-sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.st-key-workbench_stage [data-testid="stHorizontalBlock"] { gap: 4px; }
.st-key-workbench_stage [data-testid="stHorizontalBlock"] button { width: 100%; padding-inline: 3px; }
.st-key-workbench_stage :is([data-testid="stAlert"] p, button, summary p) { font-size: 13px; }
.st-key-workbench_stage details, .st-key-workbench_thought details { border-radius: 8px; }

.st-key-workbench_messages {
    max-height: max(270px, calc(100svh - 242px));
    scrollbar-color: var(--studio-line) transparent;
    scrollbar-width: thin;
}
.st-key-workbench_messages:has(.workbench-opening) {
    height: auto !important;
    min-height: clamp(235px, 34vh, 380px);
    max-height: none;
}
.st-key-workbench_chat [data-testid="stChatMessage"] {
    align-items: flex-start;
    gap: 10px;
    padding: 13px 0;
    background: transparent;
}
.st-key-workbench_chat [data-testid="stChatMessageContent"] { min-width: 0; overflow-wrap: anywhere; }
.st-key-workbench_chat [data-testid="stChatMessageContent"] p { font-size: 15px; line-height: 1.75; }
.st-key-workbench_chat [data-testid="stChatMessageContent"] strong { color: var(--studio-blue); }
.chat-speaker { color: var(--studio-muted); font: 650 12px/1.5 var(--studio-body); }
.st-key-workbench_chat [data-testid="stChatMessage"]:has(.chat-user) {
    border-radius: 10px;
    padding: 12px 14px;
    background: var(--studio-tint);
}
.workbench-opening { padding: clamp(8px, 3.5vh, 38px) 0 6px; }
.workbench-opening h2 {
    margin: 0;
    padding: 0;
    color: var(--studio-ink);
    font: 620 clamp(34px, 4.1vw, 63px)/1.19 var(--studio-body);
    letter-spacing: -.065em;
    overflow-wrap: break-word;
}
.workbench-opening h2 span { color: var(--studio-blue); }
.st-key-workbench_chat .workbench-opening p {
    max-width: 34em;
    margin: 18px 0 0;
    color: var(--studio-muted);
    font: 15px/1.82 var(--studio-body);
}
.st-key-workbench_starters button {
    min-height: 34px;
    padding: 4px 13px;
    border: 1px solid var(--studio-line);
    border-radius: 999px;
    color: var(--studio-blue);
    background: var(--studio-input);
    font-size: 13px;
}
.st-key-workbench_starters button:hover { border-color: var(--studio-blue); background: var(--studio-tint); }
.st-key-workbench_chat [data-testid="stChatInput"] {
    background: var(--studio-input);
    border: 1px solid var(--studio-line);
    border-radius: 12px;
    box-shadow: 0 4px 15px var(--studio-shadow), inset 0 1px var(--studio-glass-edge);
}
.st-key-workbench_chat [data-testid="stChatInput"] textarea { font-size: 15px; }
.st-key-workbench_chat [data-testid="stChatInput"] button { min-width: 42px; min-height: 42px; }

.st-key-workbench_thought [role="tablist"] { gap: 0; }
.st-key-workbench_thought [role="tab"] { min-height: 40px; padding-inline: 7px; }
.st-key-workbench_thought [role="tab"] p { font-size: 13px; white-space: nowrap; }
.st-key-workbench_thought [role="tab"][aria-selected="true"] { color: var(--studio-blue); }
.st-key-workbench_thought [data-testid="stForm"] { border-color: var(--studio-line); border-radius: 8px; }

.orbit-empty {
    position: relative;
    margin: 0;
    padding: 0 0 20px;
    isolation: isolate;
    overflow: clip;
    border: 1px solid var(--studio-glass-edge);
    border-radius: 12px;
    box-shadow: inset 0 0 0 1px var(--studio-line), 0 5px 18px var(--studio-shadow);
    background:
        radial-gradient(ellipse at 26% 22%, var(--studio-halo-ice), transparent 66%),
        radial-gradient(ellipse at 76% 42%, var(--studio-halo-blue), transparent 72%),
        var(--studio-sheet);
}
.orbit-art {
    min-height: clamp(225px, 24vw, 325px);
    position: relative;
    isolation: isolate;
    overflow: clip;
}
.orbit-grain {
    position: absolute;
    inset: 0;
    z-index: -1;
    background:
        radial-gradient(circle, var(--studio-muted) .6px, transparent 1px) 4px 9px / 23px 19px,
        radial-gradient(circle, var(--studio-blue) .6px, transparent 1px) 1px 4px / 41px 33px;
    opacity: .27;
    mask-image: radial-gradient(ellipse at center, black 9%, transparent 75%);
}
.orbit-plane {
    position: absolute;
    inset: 50% auto auto 50%;
    width: 69%;
    aspect-ratio: 2.45;
    transform: translate(-50%, -50%) rotate(var(--tilt));
    border: 1px solid var(--studio-orbit-wire);
    border-radius: 50%;
    box-shadow: 0 0 18px var(--studio-glow), inset 0 0 12px var(--studio-glow);
}
.orbit-far { --tilt: -32deg; opacity: .7; }
.orbit-near { --tilt: -19deg; }
.orbit-crossing { --tilt: 29deg; width: 57%; opacity: .5; }
.orbit-plane::after {
    content: "";
    position: absolute;
    inset: -2px;
    border-radius: 50%;
    padding: 3px;
    background: conic-gradient(from 75deg, transparent 0 37%, var(--studio-blue) 53%, var(--studio-highlight) 61%, transparent 70%);
    mask: linear-gradient(black 0 0) content-box, linear-gradient(black 0 0);
    mask-composite: exclude;
    animation: orbit-shimmer 8s ease-in-out infinite alternate;
}
.orbit-far::after { animation-delay: -3s; }
.orbit-crossing::after { animation-delay: -5s; }
.orbit-track {
    position: absolute;
    top: 50%;
    width: 100%;
    aspect-ratio: 1;
    transform: translateY(-50%) scaleY(.408);
}
.orbit-track i {
    position: absolute;
    inset: 0;
    animation: orbit-travel 15s linear infinite;
}
.orbit-track i::after {
    content: "";
    position: absolute;
    top: 50%;
    right: 0;
    width: 5px;
    height: 10px;
    border-radius: 100%;
    background: var(--studio-cyan);
    box-shadow: 0 0 9px 2px var(--studio-blue);
    transform: translate(50%, -50%);
}
.orbit-far .orbit-track i { animation-duration: 22s; animation-delay: -9s; }
.orbit-far .orbit-track i::after { background: var(--studio-highlight); }
.orbit-seed {
    position: absolute;
    inset: 50% auto auto 50%;
    width: 9px;
    height: 9px;
    border-radius: 50%;
    transform: translate(-50%, -50%);
    background: var(--studio-highlight);
    box-shadow: 0 0 5px 2px var(--studio-halo-gold), 0 0 28px 9px var(--studio-glow);
    animation: orbit-shimmer 5s ease-in-out infinite alternate;
}
.orbit-caption {
    position: absolute;
    color: var(--studio-muted);
    font: 12px/1.4 var(--studio-body);
}
.orbit-question { top: 22%; right: 22%; }
.orbit-elements { left: 16%; bottom: 25%; }
.orbit-relations { right: 15%; bottom: 23%; }
.orbit-empty p { margin: 0 auto; padding: 0 14px; text-align: center; color: var(--studio-muted); font: 13px/1.6 var(--studio-body); }
@keyframes orbit-shimmer { from { opacity: .45; } to { opacity: 1; } }
@keyframes orbit-travel { to { transform: rotate(360deg); } }

.map-legend {
    list-style: none;
    display: flex;
    flex-wrap: wrap;
    gap: 8px 13px;
    margin: 5px 0 0;
    padding: 6px 0 0;
}
.map-legend li { display: flex; align-items: center; gap: 6px; color: var(--studio-muted); font: 12px/1.4 var(--studio-body); }
.map-legend i { width: 8px; height: 8px; border: 2px solid var(--legend-color); border-radius: 2px; }

@container workbench (max-width: 900px) {
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-workbench_stage):has(> [data-testid="stColumn"] .st-key-workbench_chat) {
        grid-template-columns: minmax(162px, 1fr) minmax(0, 3fr);
    }
    [data-testid="stColumn"]:has(.st-key-workbench_thought) { grid-column: 1 / -1; }
    .st-key-workbench_chat { border-right: 0; }
    .st-key-workbench_thought { padding: 18px 16px; border-top: 1px solid var(--studio-line); }
    .orbit-art { min-height: 260px; }
    .orbit-plane { width: min(69%, 370px); }
    .orbit-crossing { width: min(57%, 310px); }
}
@container workbench (max-width: 560px) {
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-workbench_stage):has(> [data-testid="stColumn"] .st-key-workbench_chat) {
        grid-template-columns: minmax(0, 1fr);
    }
    .st-key-workbench_stage { padding: 12px; border-bottom: 1px solid var(--studio-line); }
    .stage-journey { display: flex; flex-wrap: wrap; gap: 2px; margin-top: 5px; }
    .stage-journey li { min-height: 25px; padding: 2px 5px; font-size: 12px; gap: 4px; }
    .stage-journey span { font-size: 10px; }
    .st-key-workbench_chat { padding: 12px 12px 18px; border: 0; }
    .workbench-opening { padding-top: 8px; }
    .st-key-workbench_messages { max-height: max(215px, 50svh); }
    .st-key-workbench_messages:has(.workbench-opening) { min-height: 0; }
}
@media (prefers-reduced-motion: reduce) {
    .orbit-plane::after, .orbit-seed, .orbit-track i { animation: none; }
}
</style>
"""
