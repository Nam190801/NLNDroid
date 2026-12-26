import base64
import concurrent.futures
import contextlib
import ctypes
import json
import os
import queue
import secrets
import shutil
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

import webview
import macro_engine


HTML_TEMPLATE = r'''<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:;">
  <title>NLNDroid</title>
  <style>
    :root {
      --bg-base: #070b14;
      --text-main: #f1f5f9;
      --text-soft: #cbd5e1;
      --text-muted: #94a3b8;
      --cyan: #22d3ee;
      --blue: #2563eb;
      --emerald: #34d399;
      --rose: #fb7185;
      --amber: #fcd34d;
    }
    * { box-sizing: border-box; }
    html, body {
      margin: 0;
      padding: 0;
      width: 100%;
      height: 100vh;
      overflow: hidden;
      background:
        radial-gradient(660px circle at 10% 10%, rgba(34, 211, 238, 0.24), transparent 58%),
        radial-gradient(580px circle at 90% 14%, rgba(59, 130, 246, 0.26), transparent 60%),
        radial-gradient(720px circle at 62% 90%, rgba(14, 165, 233, 0.20), transparent 62%),
        radial-gradient(500px circle at 20% 85%, rgba(99, 102, 241, 0.16), transparent 60%),
        var(--bg-base);
      color: var(--text-main);
      font-family: "Segoe UI Variable", "Segoe UI", -apple-system, BlinkMacSystemFont, "Helvetica Neue", sans-serif;
      font-size: 13px;
      -webkit-font-smoothing: antialiased;
      user-select: none;
    }

    input, select, button { font-family: inherit; }
    input, textarea { user-select: text; }

    .app-shell {
      width: 100%;
      height: 100vh;
      padding: 14px 16px;
      display: flex;
      flex-direction: column;
      gap: 12px;
      overflow: hidden;
    }

    .glass-panel {
      background: linear-gradient(155deg, rgba(255, 255, 255, 0.088), rgba(255, 255, 255, 0.028));
      backdrop-filter: blur(22px) saturate(155%);
      -webkit-backdrop-filter: blur(22px) saturate(155%);
      border: 1px solid rgba(255, 255, 255, 0.13);
      box-shadow: 0 12px 34px rgba(0, 0, 0, 0.26), inset 0 1px 0 rgba(255, 255, 255, 0.22);
    }

    .glass-card {
      background: linear-gradient(160deg, rgba(255, 255, 255, 0.072), rgba(255, 255, 255, 0.022));
      border: 1px solid rgba(255, 255, 255, 0.10);
      box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.16);
      border-radius: 16px;
      position: relative;
      overflow: hidden;
      flex-shrink: 0;
      transition: background 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
    }

    .glass-card:hover {
      background: linear-gradient(160deg, rgba(255, 255, 255, 0.115), rgba(255, 255, 255, 0.04));
      border-color: rgba(125, 211, 252, 0.34);
    }

    .glass-card.is-running {
      background: linear-gradient(145deg, rgba(16, 185, 129, 0.18), rgba(34, 211, 238, 0.14) 55%, rgba(255, 255, 255, 0.08));
      border-color: rgba(52, 211, 153, 0.48);
      box-shadow: 0 10px 28px rgba(16, 185, 129, 0.15), inset 0 1px 0 rgba(255, 255, 255, 0.34);
    }

    .glass-card.is-running:hover {
      background: linear-gradient(145deg, rgba(16, 185, 129, 0.24), rgba(34, 211, 238, 0.18) 55%, rgba(255, 255, 255, 0.10));
      border-color: rgba(110, 231, 183, 0.65);
    }

    .glass-card.is-expanded {
      background: linear-gradient(150deg, rgba(34, 211, 238, 0.16), rgba(37, 99, 235, 0.12));
      border-color: rgba(56, 189, 248, 0.62);
      box-shadow: 0 12px 32px rgba(14, 165, 233, 0.20), inset 0 1px 0 rgba(255, 255, 255, 0.36);
    }

    .glass-card.is-running.is-expanded {
      background: linear-gradient(145deg, rgba(16, 185, 129, 0.23), rgba(34, 211, 238, 0.18) 55%, rgba(37, 99, 235, 0.14));
      border-color: rgba(52, 211, 153, 0.72);
    }

    .running-bar {
      position: absolute;
      left: 0;
      top: 10px;
      bottom: 10px;
      width: 4px;
      border-radius: 0 4px 4px 0;
      background: var(--emerald);
      box-shadow: 0 0 12px var(--emerald);
    }

    .glass-drawer {
      background: linear-gradient(165deg, rgba(7, 13, 25, 0.50), rgba(10, 18, 34, 0.66));
      border-top: 1px solid rgba(255, 255, 255, 0.10);
      padding: 14px 16px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }

    .glass-pill {
      background: rgba(255, 255, 255, 0.075);
      border: 1px solid rgba(255, 255, 255, 0.13);
      box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.18);
      color: var(--text-soft);
      border-radius: 999px;
      padding: 6px 12px;
      font-size: 12px;
      cursor: pointer;
      transition: all 0.16s ease;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      white-space: nowrap;
    }

    .glass-pill:hover:not(:disabled) {
      background: rgba(255, 255, 255, 0.15);
      border-color: rgba(125, 211, 252, 0.48);
      color: #ffffff;
    }

    .glass-pill:disabled { opacity: 0.45; cursor: not-allowed; }

    .glass-pill.is-active {
      background: linear-gradient(135deg, rgba(34, 211, 238, 0.34), rgba(37, 99, 235, 0.38));
      border-color: rgba(103, 232, 249, 0.72);
      color: #ffffff;
      box-shadow: 0 4px 14px rgba(34, 211, 238, 0.25), inset 0 1px 0 rgba(255, 255, 255, 0.35);
    }

    .glass-btn-primary {
      background: linear-gradient(135deg, rgba(14, 165, 233, 0.94), rgba(37, 99, 235, 0.94));
      border: 1px solid rgba(186, 230, 253, 0.58);
      box-shadow: 0 8px 22px rgba(14, 165, 233, 0.34), inset 0 1px 0 rgba(255, 255, 255, 0.45);
      color: #ffffff;
      border-radius: 999px;
      padding: 7px 16px;
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      transition: all 0.16s ease;
      white-space: nowrap;
    }

    .glass-btn-primary:hover:not(:disabled) { filter: brightness(1.1); transform: translateY(-1px); }
    .glass-btn-primary:disabled { opacity: 0.5; cursor: not-allowed; transform: none; }

    .glass-btn-start {
      background: linear-gradient(135deg, rgba(16, 185, 129, 0.30), rgba(6, 182, 212, 0.30));
      border: 1px solid rgba(52, 211, 153, 0.58);
      color: #6ee7b7;
      box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.26);
      border-radius: 12px;
      width: 36px;
      height: 36px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      transition: all 0.15s ease;
    }

    .glass-btn-start:hover:not(:disabled) {
      background: linear-gradient(135deg, rgba(16, 185, 129, 0.52), rgba(6, 182, 212, 0.46));
      color: #ffffff;
      transform: scale(1.05);
    }

    .glass-btn-stop {
      background: linear-gradient(145deg, rgba(244, 63, 94, 0.28), rgba(190, 18, 60, 0.22));
      border: 1px solid rgba(251, 113, 133, 0.54);
      color: #fda4af;
      box-shadow: inset 0 1px 0 rgba(255, 228, 230, 0.24);
      border-radius: 12px;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 5px;
      transition: all 0.15s ease;
    }

    .glass-btn-stop:hover:not(:disabled) {
      background: linear-gradient(145deg, rgba(244, 63, 94, 0.48), rgba(190, 18, 60, 0.36));
      color: #ffffff;
    }

    .glass-btn-stop.icon-btn { width: 36px; height: 36px; }
    .glass-btn-stop.pill-btn { border-radius: 999px; padding: 6px 12px; font-size: 12px; }
    .glass-btn-start:disabled, .glass-btn-stop:disabled { opacity: 0.45; cursor: not-allowed; transform: none; }

    .glass-input {
      background: rgba(7, 13, 25, 0.60);
      border: 1px solid rgba(255, 255, 255, 0.14);
      box-shadow: inset 0 2px 5px rgba(0, 0, 0, 0.35);
      color: #f8fafc;
      border-radius: 11px;
      padding: 7px 11px;
      font-size: 12.5px;
      outline: none;
      transition: border-color 0.16s ease;
    }

    .glass-input:focus { border-color: rgba(56, 189, 248, 0.76); }
    .glass-input:disabled { opacity: 0.55; cursor: not-allowed; }
    .glass-input option { background: #0f172a; color: #f8fafc; }

    .toggle-track {
      width: 40px;
      height: 22px;
      border-radius: 999px;
      background: rgba(255, 255, 255, 0.13);
      border: 1px solid rgba(255, 255, 255, 0.18);
      position: relative;
      transition: all 0.2s ease;
      cursor: pointer;
      flex-shrink: 0;
      padding: 0;
    }

    .toggle-track.is-on {
      background: linear-gradient(135deg, #22d3ee, #2563eb);
      border-color: rgba(186, 230, 253, 0.65);
      box-shadow: 0 0 14px rgba(34, 211, 238, 0.45);
    }

    .toggle-track:disabled { opacity: 0.45; cursor: not-allowed; }

    .toggle-thumb {
      width: 16px;
      height: 16px;
      border-radius: 999px;
      background: #ffffff;
      box-shadow: 0 2px 6px rgba(0, 0, 0, 0.35);
      position: absolute;
      top: 2px;
      left: 2px;
      transition: transform 0.2s ease;
    }

    .toggle-track.is-on .toggle-thumb { transform: translateX(18px); }

    /* Header */
    .header-bar {
      border-radius: 18px;
      padding: 10px 16px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-shrink: 0;
    }

    .brand-group { display: flex; align-items: center; gap: 11px; min-width: 0; }
    .brand-logo {
      width: 38px;
      height: 38px;
      border-radius: 11px;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
      flex-shrink: 0;
      box-shadow: 0 6px 18px rgba(34, 211, 238, 0.30);
    }
    .brand-logo img {
      width: 100%;
      height: 100%;
      object-fit: contain;
      display: block;
    }
    .brand-title { font-size: 16px; font-weight: 700; letter-spacing: -0.01em; color: #ffffff; }
    .badge-free {
      font-size: 10.5px;
      padding: 2px 8px;
      border-radius: 999px;
      background: rgba(52, 211, 153, 0.16);
      border: 1px solid rgba(52, 211, 153, 0.38);
      color: #6ee7b7;
      font-weight: 600;
    }
    .brand-sub { font-size: 12px; color: rgba(203, 213, 225, 0.78); }
    .header-actions { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }

    /* Notice & Progress Banner */
    .banner-strip {
      border-radius: 14px;
      padding: 9px 14px;
      display: none;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-shrink: 0;
      font-size: 12.5px;
    }
    .banner-strip.is-visible { display: flex; }
    .banner-progress-wrap {
      flex: 1;
      display: flex;
      flex-direction: column;
      gap: 5px;
      min-width: 0;
    }
    .progress-rail {
      width: 100%;
      height: 6px;
      border-radius: 999px;
      background: rgba(255, 255, 255, 0.10);
      overflow: hidden;
    }
    .progress-fill {
      height: 100%;
      width: 0%;
      border-radius: 999px;
      background: linear-gradient(90deg, #22d3ee, #3b82f6);
      transition: width 0.25s ease;
    }

    /* Full-height 2-slide stage (adapts cleanly to window resize, zero vỡ size) */
    .slide-viewport {
      flex: 1;
      min-height: 0;
      width: 100%;
      overflow: hidden;
      position: relative;
    }

    .slide-track {
      display: flex;
      width: 200%;
      height: 100%;
      transition: transform 0.42s cubic-bezier(0.22, 1, 0.36, 1);
      will-change: transform;
    }

    .slide-track.show-create { transform: translateX(-50%); }

    .slide-page {
      width: 50%;
      height: 100%;
      flex-shrink: 0;
      display: flex;
      flex-direction: column;
      gap: 10px;
      min-height: 0;
    }

    /* Toolbar */
    .toolbar {
      border-radius: 16px;
      padding: 9px 14px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
      flex-shrink: 0;
    }
    .toolbar-left { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    .count-label { font-size: 13.5px; font-weight: 600; color: #ffffff; }
    .count-running { color: #6ee7b7; font-weight: 500; }
    .filter-group { display: flex; align-items: center; gap: 5px; }
    .search-wrap { position: relative; flex: 1; max-width: 300px; min-width: 180px; }
    .search-wrap svg {
      position: absolute;
      left: 11px;
      top: 50%;
      transform: translateY(-50%);
      width: 14px;
      height: 14px;
      color: var(--text-muted);
      pointer-events: none;
    }
    .search-input {
      width: 100%;
      border-radius: 999px;
      padding: 6px 12px 6px 32px;
      font-size: 12px;
    }

    /* Machine List Box */
    .list-shell {
      border-radius: 20px;
      flex: 1;
      min-height: 0;
      display: flex;
      flex-direction: column;
      overflow: hidden;
      padding: 10px 12px;
      gap: 8px;
    }

    .list-header {
      display: grid;
      grid-template-columns: 4fr 2fr 2fr 1.1fr 1.1fr 1.4fr;
      align-items: center;
      gap: 10px;
      padding: 4px 14px;
      font-size: 11px;
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: rgba(103, 232, 249, 0.85);
      flex-shrink: 0;
    }

    .machine-scroll {
      flex: 1;
      min-height: 0;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 8px;
      padding-right: 4px;
    }

    .machine-row {
      display: grid;
      grid-template-columns: 4fr 2fr 2fr 1.1fr 1.1fr 1.4fr;
      align-items: center;
      gap: 10px;
      padding: 11px 14px;
      cursor: pointer;
    }

    .cell-device { display: flex; align-items: center; gap: 11px; min-width: 0; }
    .dev-icon {
      width: 38px;
      height: 38px;
      border-radius: 12px;
      display: flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
      background: rgba(255, 255, 255, 0.075);
      border: 1px solid rgba(255, 255, 255, 0.14);
      color: #a5f3fc;
    }
    .dev-icon.is-running {
      color: #a7f3d0;
      border-color: rgba(110, 231, 183, 0.62);
      background: rgba(16, 185, 129, 0.22);
      box-shadow: 0 0 14px rgba(52, 211, 153, 0.28);
    }
    .dev-name { font-size: 13.5px; font-weight: 600; color: #ffffff; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .dev-model { font-size: 11.5px; color: var(--text-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 2px; }
    .glass-card.is-running .dev-model { color: rgba(226, 232, 240, 0.85); }

    .cell-android { font-size: 12px; }
    .cell-android .sub { font-size: 11px; color: var(--text-muted); margin-top: 2px; }
    .glass-card.is-running .cell-android .sub { color: rgba(226, 232, 240, 0.78); }

    .cell-badges { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
    .chip {
      font-size: 10.5px;
      padding: 2px 7px;
      border-radius: 999px;
      background: rgba(255, 255, 255, 0.08);
      border: 1px solid rgba(255, 255, 255, 0.13);
      color: #e2e8f0;
    }
    .chip-root { background: rgba(251, 191, 36, 0.18); border-color: rgba(252, 211, 77, 0.42); color: #fde68a; border-radius: 6px; }
    .chip-proxy { background: rgba(34, 211, 238, 0.18); border-color: rgba(103, 232, 249, 0.42); color: #a5f3fc; border-radius: 6px; }

    .cell-disk { text-align: right; font-size: 12px; }
    .cell-disk .used { color: #f8fafc; font-weight: 600; }
    .cell-disk .cap { font-size: 10.5px; color: var(--text-muted); }

    .cell-status { text-align: center; }
    .status-on {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      font-size: 11px;
      padding: 3px 9px;
      border-radius: 999px;
      background: rgba(52, 211, 153, 0.18);
      border: 1px solid rgba(52, 211, 153, 0.44);
      color: #6ee7b7;
      font-weight: 600;
    }
    .status-busy {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      font-size: 11px;
      padding: 3px 9px;
      border-radius: 999px;
      background: rgba(56, 189, 248, 0.18);
      border: 1px solid rgba(56, 189, 248, 0.42);
      color: #7dd3fc;
      font-weight: 600;
    }
    .status-off { font-size: 12px; color: var(--text-muted); }

    .cell-actions { display: flex; align-items: center; justify-content: flex-end; gap: 7px; }
    .btn-dots {
      width: 36px;
      height: 36px;
      border-radius: 12px;
      padding: 0;
    }

    /* Accordion Drawer */
    .drawer-actions {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding-bottom: 10px;
      border-bottom: 1px solid rgba(255, 255, 255, 0.10);
    }
    .drawer-actions-left { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
    .drawer-status-line { font-size: 11.5px; color: #7dd3fc; }

    .settings-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 20px;
    }
    .settings-col { display: flex; flex-direction: column; gap: 11px; }
    .settings-col.right-col { border-left: 1px solid rgba(255, 255, 255, 0.10); padding-left: 20px; }
    .col-heading {
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: rgba(103, 232, 249, 0.92);
    }
    .field-block { display: flex; flex-direction: column; gap: 5px; }
    .field-label { font-size: 12px; font-weight: 600; color: #e2e8f0; }
    .field-hint { font-size: 11px; color: var(--text-muted); margin: 0; line-height: 1.45; }
    .toggle-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
    .toggle-title { font-size: 12.5px; font-weight: 600; color: #ffffff; }
    .toggle-sub { font-size: 11px; color: var(--text-muted); margin-top: 2px; }
    .proxy-row { display: flex; gap: 6px; align-items: center; }
    .proxy-row select { width: 112px; flex-shrink: 0; }
    .proxy-row input { flex: 1; min-width: 0; }

    /* Create Slide Page */
    .create-shell {
      border-radius: 20px;
      padding: 13px 16px;
      flex: 1;
      min-height: 0;
      display: flex;
      flex-direction: column;
      gap: 10px;
      position: relative;
      overflow: hidden;
    }
    .create-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding-bottom: 10px;
      border-bottom: 1px solid rgba(255, 255, 255, 0.10);
      flex-shrink: 0;
    }
    .create-grid {
      display: grid;
      grid-template-columns: 7fr 5fr;
      gap: 16px;
      flex: 1;
      min-height: 0;
    }
    .create-left { display: flex; flex-direction: column; gap: 9px; min-height: 0; }
    .model-grid {
      flex: 1;
      min-height: 0;
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      grid-auto-rows: max-content;
      gap: 8px;
      overflow-y: auto;
      padding-right: 4px;
      align-content: start;
    }
    .model-item {
      text-align: left;
      padding: 10px 12px;
      min-height: 54px;
      border-radius: 12px;
      cursor: pointer;
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: 3px;
      width: 100%;
    }
    .create-right {
      padding: 12px 14px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      min-height: 0;
      overflow: hidden;
    }
    .create-right .field-block { gap: 3px; }
    .create-right .field-label { font-size: 11.5px; }
    .create-right .glass-input { padding: 6px 10px; font-size: 12px; }
    .two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
    .mini-toggle {
      padding: 6px 10px;
      border-radius: 11px;
      background: rgba(255, 255, 255, 0.06);
      border: 1px solid rgba(255, 255, 255, 0.12);
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 12px;
    }

    /* Footer */
    .footer-bar {
      border-radius: 14px;
      padding: 8px 15px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      font-size: 11.5px;
      color: rgba(203, 213, 225, 0.85);
      flex-shrink: 0;
    }

    /* Modal Dialog (Rename / Delete / Update) */
    .modal-backdrop {
      position: fixed;
      inset: 0;
      z-index: 90;
      background: rgba(5, 9, 18, 0.72);
      backdrop-filter: blur(8px);
      display: none;
      align-items: center;
      justify-content: center;
      padding: 16px;
    }
    .modal-backdrop.is-open { display: flex; }
    .modal-box {
      width: 100%;
      max-width: 440px;
      border-radius: 22px;
      padding: 20px;
      background: linear-gradient(150deg, rgba(19, 30, 50, 0.96), rgba(10, 17, 31, 0.98));
      border: 1px solid rgba(255, 255, 255, 0.18);
      box-shadow: 0 24px 64px rgba(0, 0, 0, 0.72), inset 0 1px 0 rgba(255, 255, 255, 0.24);
      display: flex;
      flex-direction: column;
      gap: 14px;
    }
    .modal-title { font-size: 16px; font-weight: 700; color: #ffffff; margin: 0; }
    .modal-desc { font-size: 12.5px; color: var(--text-soft); margin: 0; line-height: 1.5; white-space: pre-line; }
    .modal-actions { display: flex; justify-content: flex-end; gap: 8px; }

    /* Treo & Macro / Multi-Sync Overlay */
    .ops-backdrop {
      position: fixed; inset: 0; z-index: 80;
      display: none; align-items: center; justify-content: center;
      padding: 20px;
      background: rgba(3, 6, 14, 0.72);
      backdrop-filter: blur(12px);
    }
    .ops-backdrop.is-open { display: flex; }
    .ops-panel {
      width: min(1040px, 100%);
      height: min(680px, 92vh);
      border-radius: 22px;
      background: linear-gradient(155deg, rgba(16, 26, 46, 0.96), rgba(9, 14, 28, 0.97));
      border: 1px solid rgba(103, 232, 249, 0.28);
      box-shadow: 0 28px 80px rgba(0, 0, 0, 0.78), inset 0 1px 0 rgba(255, 255, 255, 0.2);
      display: flex; flex-direction: column; overflow: hidden;
    }
    .ops-head {
      display: flex; align-items: center; justify-content: space-between; gap: 12px;
      padding: 14px 18px; border-bottom: 1px solid rgba(255, 255, 255, 0.1);
    }
    .ops-tabs { display: flex; gap: 6px; padding: 10px 18px 0; border-bottom: 1px solid rgba(255, 255, 255, 0.08); }
    .ops-tab {
      border: none; background: transparent; color: var(--text-muted);
      padding: 9px 14px; font-size: 13px; font-weight: 600; cursor: pointer;
      border-bottom: 2px solid transparent;
    }
    .ops-tab.is-active { color: #67e8f9; border-bottom-color: #22d3ee; }
    .ops-body { flex: 1; overflow-y: auto; padding: 14px 18px 18px; display: flex; flex-direction: column; gap: 12px; }
    .ops-pane { display: none; flex-direction: column; gap: 12px; }
    .ops-pane.is-active { display: flex; }
    .ops-card {
      padding: 12px 14px; border-radius: 14px;
      background: rgba(255, 255, 255, 0.045);
      border: 1px solid rgba(255, 255, 255, 0.1);
      display: flex; flex-direction: column; gap: 10px;
    }
    .ops-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .ops-grid-machines {
      display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
      gap: 8px; max-height: 220px; overflow-y: auto;
    }
    .ops-mitem {
      display: flex; align-items: center; gap: 8px; padding: 8px 10px; border-radius: 10px;
      background: rgba(15, 23, 42, 0.65); border: 1px solid rgba(255, 255, 255, 0.1);
      font-size: 12px; cursor: pointer;
    }
    .ops-mitem.is-on { border-color: rgba(52, 211, 153, 0.45); }
    .ops-steps {
      max-height: 220px; overflow-y: auto; display: flex; flex-direction: column; gap: 5px;
    }
    .ops-step {
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
      padding: 6px 10px; border-radius: 8px; font-size: 12px;
      background: rgba(15, 23, 42, 0.72); border: 1px solid rgba(255, 255, 255, 0.08);
    }
    .ops-ram-bar {
      display: flex; align-items: center; justify-content: space-between; gap: 12px;
      font-size: 12px; color: #cbd5e1;
      padding: 8px 12px; border-radius: 10px;
      background: rgba(34, 211, 238, 0.08); border: 1px solid rgba(103, 232, 249, 0.25);
    }

    /* Scrollbars */
    ::-webkit-scrollbar { width: 6px; height: 6px; }
    ::-webkit-scrollbar-track { background: transparent; }
    ::-webkit-scrollbar-thumb { background: rgba(255, 255, 255, 0.17); border-radius: 999px; }
    ::-webkit-scrollbar-thumb:hover { background: rgba(125, 211, 252, 0.42); }
  </style>
</head>
<body>
  <div class="app-shell">

    <!-- TOP FLOATING GLASS HEADER -->
    <header class="glass-panel header-bar">
      <div class="brand-group">
        <div class="brand-logo">__BRAND_LOGO_HTML__</div>
        <div style="display:flex;align-items:center;gap:9px;flex-wrap:wrap;">
          <span class="brand-title">NLNDroid</span>
          <span id="headerVersionPill" class="chip" style="color:#a5f3fc;border-color:rgba(103,232,249,0.42);background:rgba(34,211,238,0.14);font-weight:600;">v__APP_VERSION__</span>
          <span class="badge-free">FREE FOREVER</span>
          <span class="brand-sub">Android 14 · CH Play · Tablet · TV</span>
        </div>
      </div>

      <div class="header-actions">
        <button id="btnToggleSlide" class="glass-btn-primary">
          <span id="btnSlideIcon" style="font-size:15px;line-height:1;">+</span>
          <span id="btnSlideLabel">Tạo máy mới</span>
        </button>
        <button id="btnOpenOps" class="glass-pill" style="color:#67e8f9;border-color:rgba(103,232,249,0.38);" title="Mở hàng loạt, xếp lưới, Macro & Đồng bộ tab">Treo &amp; Macro</button>
        <button id="btnPickSdk" class="glass-pill" title="Chọn thư mục Android SDK">SDK</button>
        <button id="btnOpenLog" class="glass-pill" title="Mở nhật ký của máy đang chọn">Nhật ký</button>
        <button id="btnOpenGuide" class="glass-pill" title="Mở hướng dẫn sử dụng">Hướng dẫn</button>
        <button id="btnCheckUpdate" class="glass-pill" style="color:#a5f3fc;" title="Kiểm tra phiên bản mới trên GitHub Releases">Cập nhật</button>
      </div>
    </header>

    <!-- LIVE NOTICE / SDK DOWNLOAD PROGRESS BANNER -->
    <div id="bannerStrip" class="glass-panel banner-strip">
      <div class="banner-progress-wrap">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;">
          <span id="bannerTitle" style="font-weight:600;color:#ffffff;"></span>
          <span id="bannerPercent" style="font-size:11.5px;color:#7dd3fc;"></span>
        </div>
        <span id="bannerDetail" style="font-size:11.5px;color:#cbd5e1;"></span>
        <div id="bannerProgressRail" class="progress-rail" style="display:none;">
          <div id="bannerProgressFill" class="progress-fill"></div>
        </div>
      </div>
      <div style="display:flex;align-items:center;gap:6px;flex-shrink:0;">
        <button id="btnBannerAction" class="glass-btn-primary" style="display:none;padding:5px 12px;font-size:12px;"></button>
        <button id="btnBannerClose" class="glass-pill" style="padding:4px 10px;">✕</button>
      </div>
    </div>

    <!-- FULL-HEIGHT 2-SLIDE STAGE -->
    <div class="slide-viewport">
      <div id="slideTrack" class="slide-track">

        <!-- SLIDE 1: FULL-WIDTH MACHINE LIST + INLINE ACCORDION -->
        <div class="slide-page">
          <div class="glass-panel toolbar">
            <div class="toolbar-left">
              <span id="deviceCountLabel" class="count-label">Đang tải danh sách máy…</span>
              <div class="filter-group" id="filterBar">
                <button data-filter="all" class="glass-pill is-active">Tất cả</button>
                <button data-filter="phone" class="glass-pill">Điện thoại</button>
                <button data-filter="tablet" class="glass-pill">Tablet</button>
                <button data-filter="tv" class="glass-pill">TV</button>
              </div>
            </div>
            <div class="search-wrap">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
              <input id="machineSearch" type="text" placeholder="Tìm nhanh tên máy hoặc dòng máy…" class="glass-input search-input">
            </div>
          </div>

          <div class="glass-panel list-shell">
            <div class="list-header">
              <div>Thiết bị &amp; Tên máy</div>
              <div>Android / Màn hình</div>
              <div>Cấu hình</div>
              <div style="text-align:right;">Dung lượng</div>
              <div style="text-align:center;">Trạng thái</div>
              <div style="text-align:right;padding-right:4px;">Chạy / Cấu hình</div>
            </div>
            <div id="machineList" class="machine-scroll"></div>
          </div>
        </div>

        <!-- SLIDE 2: FULL-WIDTH CREATE MACHINE STUDIO -->
        <div class="slide-page">
          <div class="glass-panel create-shell">
            <div class="create-head">
              <div style="display:flex;align-items:center;gap:12px;">
                <button id="btnCreateBack" class="glass-pill" style="color:#ffffff;">← Quay lại danh sách máy</button>
                <div>
                  <div style="font-size:15px;font-weight:700;color:#ffffff;">Tạo máy ảo Android mới</div>
                  <div style="font-size:11.5px;color:#cbd5e1;">Chọn dòng máy bên trái · Thiết lập hiệu năng, ổ cứng &amp; đồ họa bên phải</div>
                </div>
              </div>
              <span id="createCountBadge" class="glass-pill is-active" style="cursor:default;">122 dòng máy · Fake đầy đủ</span>
            </div>

            <div class="create-grid">
              <!-- Left: Category + Search + Scrollable Models -->
              <div class="create-left">
                <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
                  <span class="col-heading">1. Loại thiết bị &amp; dòng máy</span>
                  <span id="createCatHint" style="font-size:11px;color:#6ee7b7;"></span>
                </div>
                <div class="filter-group" id="createCatRow"></div>
                <input id="modelSearch" type="text" placeholder="Tìm nhanh: Galaxy S25, Tab S9, Pixel, Xiaomi, Sony TV…" class="glass-input" style="width:100%;">
                <div id="createModelGrid" class="model-grid"></div>
              </div>

              <!-- Right: Initial Setup -->
              <div class="glass-card create-right">
                <div class="col-heading">2. Thiết lập cấu hình ban đầu</div>

                <div class="field-block">
                  <label class="field-label">Tên máy của bạn</label>
                  <input id="newMachineName" type="text" class="glass-input" placeholder="Ví dụ: Máy chính, Tab giải trí…">
                </div>

                <div class="two-col">
                  <div class="field-block">
                    <label class="field-label">Hiệu năng</label>
                    <select id="newProfile" class="glass-input">
                      <option value="Siêu treo AFK">Siêu treo AFK · 1C · 1.5GB</option>
                      <option value="Siêu nhẹ">Siêu nhẹ · 2C · 2GB</option>
                      <option value="Mượt" selected>Mượt · 4C · 3GB</option>
                      <option value="Chơi game">Chơi game · 6C · 4GB</option>
                      <option value="Tối đa">Tối đa</option>
                    </select>
                  </div>
                  <div class="field-block">
                    <label class="field-label">Ổ cứng (Bộ nhớ trong)</label>
                    <select id="newStorageGb" class="glass-input">
                      <option value="8">8 GB</option>
                      <option value="16" selected>16 GB (Khuyên dùng)</option>
                      <option value="32">32 GB</option>
                      <option value="64">64 GB</option>
                    </select>
                  </div>
                </div>

                <div class="field-block">
                  <label class="field-label">Đồ họa</label>
                  <select id="newGraphics" class="glass-input">
                    <option value="GPU của máy" selected>GPU của máy (OpenGL ổn định)</option>
                    <option value="Tự động">Tự động</option>
                    <option value="GPU của máy (Vulkan)">GPU của máy (Vulkan)</option>
                    <option value="Tương thích (OpenGL)">Tương thích (OpenGL)</option>
                    <option value="Kết xuất bằng CPU">Kết xuất bằng CPU</option>
                  </select>
                </div>

                <div class="two-col">
                  <div class="mini-toggle">
                    <span>Âm thanh</span>
                    <button id="newToggleAudio" type="button" class="toggle-track is-on"><span class="toggle-thumb"></span></button>
                  </div>
                  <div class="mini-toggle">
                    <span>Bật Root sẵn</span>
                    <button id="newToggleRoot" type="button" class="toggle-track"><span class="toggle-thumb"></span></button>
                  </div>
                </div>

                <div class="field-block">
                  <label class="field-label">Proxy riêng (tùy chọn)</label>
                  <div class="proxy-row">
                    <select id="newProxyMode" class="glass-input">
                      <option value="none">Không dùng</option>
                      <option value="http">HTTP</option>
                      <option value="socks5">SOCKS5</option>
                    </select>
                    <input id="newProxyAddr" type="text" placeholder="host:port hoặc host:port:user:pass" class="glass-input">
                  </div>
                </div>

                <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;padding:5px 9px;border-radius:10px;background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.09);">
                  <div style="min-width:0;display:flex;align-items:center;gap:6px;font-size:11.5px;">
                    <span style="color:#cbd5e1;font-weight:600;flex-shrink:0;">Nơi lưu:</span>
                    <span id="createLocText" style="color:#94a3b8;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;"></span>
                  </div>
                  <button id="btnPickCreateLoc" class="glass-pill" style="padding:3px 9px;font-size:11px;flex-shrink:0;">Đổi</button>
                </div>

                <div style="margin-top:auto;padding-top:8px;border-top:1px solid rgba(255,255,255,0.10);display:flex;flex-direction:column;gap:7px;">
                  <div style="display:flex;align-items:center;justify-content:space-between;font-size:12px;">
                    <span style="color:#94a3b8;">Dòng máy chọn:</span>
                    <span id="pickedModelSummary" style="color:#7dd3fc;font-weight:600;max-width:210px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;"></span>
                  </div>
                  <div style="display:flex;gap:8px;">
                    <button id="btnCancelCreate" class="glass-pill" style="padding:7px 14px;">Hủy</button>
                    <button id="btnConfirmCreate" class="glass-btn-primary" style="flex:1;padding:7px 14px;">✓ Tạo máy ngay</button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

      </div>
    </div>

    <!-- BOTTOM GLASS STATUS BAR -->
    <footer class="glass-panel footer-bar">
      <div style="display:flex;align-items:center;gap:12px;min-width:0;">
        <span>Dung lượng máy ảo: <strong id="totalDisk" style="color:#ffffff;">0 GB</strong></span>
        <span style="opacity:0.4;">|</span>
        <span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">SDK: <span id="sdkPathLabel" style="color:#a5f3fc;"></span></span>
      </div>
      <div style="display:flex;align-items:center;gap:12px;flex-shrink:0;">
        <span style="color:#6ee7b7;font-weight:600;display:inline-flex;align-items:center;gap:4px;" title="Không analytics · Chỉ tải SDK từ dl.google.com và cập nhật SHA-256 từ GitHub Releases">
          <span>Safe Mode · Google SDK &amp; GitHub</span>
        </span>
        <span style="opacity:0.35;">|</span>
        <span style="color:#cbd5e1;font-size:11.5px;">Tác giả: <strong style="color:#f1f5f9;">Nguyen Nam</strong></span>
        <span style="opacity:0.35;">|</span>
        <span id="footerStatus" style="color:#6ee7b7;">● Sẵn sàng</span>
        <span id="versionLabel" style="color:#94a3b8;">v__APP_VERSION__</span>
      </div>
    </footer>
  </div>

  <!-- TREO / BATCH / MACRO / MULTI-SYNC OVERLAY -->
  <div id="opsBackdrop" class="ops-backdrop">
    <div class="ops-panel">
      <div class="ops-head">
        <div>
          <div style="font-size:16px;font-weight:700;color:#fff;">Treo nhiều tab · Macro · Đồng bộ thao tác</div>
          <div style="font-size:11.5px;color:#94a3b8;">100% cục bộ qua ADB nội bộ — không quảng cáo, không kết nối ngoài.</div>
        </div>
        <button id="btnCloseOps" class="glass-pill">Đóng ✕</button>
      </div>
      <div class="ops-tabs">
        <button class="ops-tab is-active" data-opstab="batch">Hàng loạt &amp; Xếp lưới</button>
        <button class="ops-tab" data-opstab="macro">Macro ghi / phát lặp</button>
        <button class="ops-tab" data-opstab="sync">Đồng bộ nhiều tab</button>
      </div>
      <div class="ops-body">
        <div id="opsRamInfo" class="ops-ram-bar">Đang đọc thông tin RAM…</div>

        <!-- TAB 1: BATCH & TILE -->
        <div class="ops-pane is-active" data-opspane="batch">
          <div class="ops-card">
            <div class="ops-row" style="justify-content:space-between;">
              <strong style="font-size:13px;color:#fff;">Chọn máy ảo để thao tác hàng loạt</strong>
              <div class="ops-row">
                <button id="batchSelAll" class="glass-pill" style="padding:4px 10px;font-size:11.5px;">Chọn tất cả</button>
                <button id="batchSelOff" class="glass-pill" style="padding:4px 10px;font-size:11.5px;">Chỉ máy tắt</button>
                <button id="batchSelOn" class="glass-pill" style="padding:4px 10px;font-size:11.5px;">Chỉ máy chạy</button>
                <button id="batchSelNone" class="glass-pill" style="padding:4px 10px;font-size:11.5px;">Bỏ chọn</button>
              </div>
            </div>
            <div id="batchMachineGrid" class="ops-grid-machines"></div>
            <div class="ops-row">
              <label style="font-size:12px;color:#cbd5e1;">Độ trễ mở so le (giây/tab):</label>
              <input id="batchDelaySec" type="number" min="1" max="30" value="4" class="glass-input" style="width:74px;">
              <button id="btnBatchStart" class="glass-btn-primary">▶ Mở hàng loạt đã chọn</button>
              <button id="btnBatchStop" class="glass-btn-stop">■ Dừng đã chọn</button>
              <span id="batchMsg" style="font-size:12px;color:#7dd3fc;"></span>
            </div>
          </div>

          <div class="ops-card">
            <strong style="font-size:13px;color:#fff;">Sắp xếp cửa sổ máy ảo dạng lưới (Tile)</strong>
            <div class="ops-row">
              <label style="font-size:12px;color:#cbd5e1;">Số cột:</label>
              <select id="tileCols" class="glass-input" style="width:120px;">
                <option value="0">Tự động</option>
                <option value="2">2 cột</option>
                <option value="3">3 cột</option>
                <option value="4">4 cột</option>
                <option value="5">5 cột</option>
                <option value="6">6 cột</option>
              </select>
              <label style="font-size:12px;color:#cbd5e1;">Kích thước:</label>
              <select id="tileScale" class="glass-input" style="width:130px;">
                <option value="1.0">Vừa khít (100%)</option>
                <option value="0.88" selected>Nhỏ hơn (88%)</option>
                <option value="0.8">Gọn nhẹ (80%)</option>
                <option value="0.68">Rất nhỏ (68%)</option>
              </select>
              <button id="btnTileWindows" class="glass-pill" style="color:#67e8f9;">⊞ Xếp lưới cửa sổ</button>
              <button id="btnMinimizeAll" class="glass-pill">Thu nhỏ tất cả</button>
              <button id="btnRestoreAll" class="glass-pill">Hiện tất cả</button>
              <span id="tileMsg" style="font-size:12px;color:#6ee7b7;"></span>
            </div>
          </div>
        </div>

        <!-- TAB 2: MACRO -->
        <div class="ops-pane" data-opspane="macro">
          <div class="ops-card">
            <div class="ops-row" style="justify-content:space-between;">
              <div class="ops-row">
                <label style="font-size:12px;color:#cbd5e1;">Kịch bản:</label>
                <select id="macroSelect" class="glass-input" style="min-width:190px;"></select>
                <input id="macroNameInput" type="text" placeholder="Tên macro mới…" class="glass-input" style="width:170px;">
                <button id="btnMacroSave" class="glass-btn-primary" style="padding:6px 12px;font-size:12px;">Lưu kịch bản</button>
                <button id="btnMacroNew" class="glass-pill" style="padding:6px 10px;font-size:12px;">Mới</button>
                <button id="btnMacroDelete" class="glass-btn-stop" style="padding:6px 10px;font-size:12px;">Xóa</button>
              </div>
            </div>
            <div class="ops-row">
              <label style="font-size:12px;color:#cbd5e1;">Ghi từ máy đang chạy:</label>
              <select id="macroRecMachine" class="glass-input" style="min-width:170px;"></select>
              <button id="btnMacroRecStart" class="glass-pill" style="color:#fb7185;border-color:rgba(251,113,133,0.45);">● Bắt đầu ghi (ADB)</button>
              <button id="btnMacroRecStop" class="glass-pill">■ Dừng &amp; nạp bước</button>
              <span id="macroRecStatus" style="font-size:12px;color:#fcd34d;"></span>
            </div>
          </div>

          <div class="ops-card">
            <div class="ops-row" style="justify-content:space-between;">
              <strong style="font-size:12.5px;color:#fff;">Danh sách bước (<span id="macroStepCount">0</span>)</strong>
              <button id="btnMacroClearSteps" class="glass-pill" style="padding:3px 9px;font-size:11px;">Xóa hết bước</button>
            </div>
            <div id="macroStepsList" class="ops-steps"></div>
            <div class="ops-row">
              <select id="stepType" class="glass-input" style="width:110px;">
                <option value="tap">Tap (x,y)</option>
                <option value="swipe">Swipe</option>
                <option value="text">Gửi chữ</option>
                <option value="key">Phím Android</option>
                <option value="wait">Chờ (ms)</option>
              </select>
              <input id="stepA" type="text" placeholder="x / text / keycode" class="glass-input" style="width:105px;">
              <input id="stepB" type="text" placeholder="y / dur" class="glass-input" style="width:76px;">
              <input id="stepC" type="text" placeholder="x2" class="glass-input" style="width:66px;display:none;">
              <input id="stepD" type="text" placeholder="y2" class="glass-input" style="width:66px;display:none;">
              <input id="stepDur" type="number" value="300" min="30" max="10000" title="Thời gian vuốt (ms)" class="glass-input" style="width:74px;display:none;">
              <input id="stepWait" type="number" value="600" min="0" max="3600000" title="Chờ sau bước (ms)" placeholder="Chờ ms" class="glass-input" style="width:92px;">
              <button id="btnStepAdd" class="glass-pill">+ Thêm bước</button>
            </div>
            <div style="font-size:11px;color:#94a3b8;">Mã phím hay dùng: 3 = Home · 4 = Back · 66 = Enter · 187 = Đa nhiệm (Recents) · 24/25 = Âm lượng</div>
          </div>

          <div class="ops-card">
            <strong style="font-size:12.5px;color:#fff;">Phát lặp ngầm (không chiếm chuột thật)</strong>
            <div id="macroTargetGrid" class="ops-grid-machines" style="max-height:120px;"></div>
            <div class="ops-row">
              <label style="font-size:12px;color:#cbd5e1;">Lặp (0=vô hạn):</label>
              <input id="macroLoops" type="number" value="0" min="0" max="999999" class="glass-input" style="width:82px;">
              <label style="font-size:12px;color:#cbd5e1;">Trễ ngẫu nhiên ±ms:</label>
              <input id="macroDelayJit" type="number" value="150" min="0" max="10000" class="glass-input" style="width:80px;">
              <label style="font-size:12px;color:#cbd5e1;">Lệch tọa độ ±px:</label>
              <input id="macroCoordJit" type="number" value="4" min="0" max="50" class="glass-input" style="width:70px;">
              <button id="btnMacroPlay" class="glass-btn-primary">▶ Chạy macro</button>
              <button id="btnMacroStopAll" class="glass-btn-stop">■ Dừng hết macro</button>
            </div>
            <div id="macroRunStatus" style="font-size:12px;color:#6ee7b7;"></div>
          </div>
        </div>

        <!-- TAB 3: MULTI-SYNC -->
        <div class="ops-pane" data-opspane="sync">
          <div class="ops-card">
            <div class="ops-row">
              <label style="font-size:12px;color:#cbd5e1;">Tab Chính (Master):</label>
              <select id="syncMasterSelect" class="glass-input" style="min-width:200px;"></select>
              <label style="font-size:12px;color:#cbd5e1;">Trễ ngẫu nhiên (ms):</label>
              <input id="syncDelayJit" type="number" value="0" min="0" max="5000" title="0 = đồng bộ trực tiếp thời gian thực (~10ms)" class="glass-input" style="width:78px;">
              <label style="font-size:12px;color:#cbd5e1;">Lệch tọa độ ±px:</label>
              <input id="syncCoordJit" type="number" value="0" min="0" max="40" class="glass-input" style="width:70px;">
            </div>
            <div>
              <div style="font-size:12px;color:#cbd5e1;margin-bottom:6px;">Chọn các tab Phụ (Slaves) nhận thao tác chạm/vuốt theo tỉ lệ màn hình:</div>
              <div id="syncSlaveGrid" class="ops-grid-machines" style="max-height:170px;"></div>
            </div>
            <div class="ops-row">
              <button id="btnSyncStart" class="glass-btn-primary">Bật Đồng Bộ</button>
              <button id="btnSyncStop" class="glass-btn-stop">Tắt Đồng Bộ</button>
              <span id="syncStatus" style="font-size:12px;color:#7dd3fc;">Đang tắt</span>
            </div>
          </div>

          <div class="ops-card">
            <strong style="font-size:12.5px;color:#fff;">Gửi phím / văn bản nhanh tới cả nhóm đồng bộ</strong>
            <div class="ops-row">
              <button class="glass-pill" data-synckey="3">Home</button>
              <button class="glass-pill" data-synckey="4">Back</button>
              <button class="glass-pill" data-synckey="187">Đa nhiệm</button>
              <button class="glass-pill" data-synckey="66">Enter</button>
              <input id="syncTextInput" type="text" placeholder="Nhập văn bản (không dấu) gửi đồng loạt…" class="glass-input" style="flex:1;min-width:180px;">
              <button id="btnSyncSendText" class="glass-pill" style="color:#67e8f9;">Gửi chữ</button>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>

  <!-- MODAL FOR RENAME / DELETE / UPDATE -->
  <div id="modalBackdrop" class="modal-backdrop">
    <div class="modal-box">
      <h3 id="modalTitle" class="modal-title"></h3>
      <p id="modalDesc" class="modal-desc"></p>
      <input id="modalInput" type="text" class="glass-input" style="display:none;width:100%;">
      <div id="modalActions" class="modal-actions"></div>
    </div>
  </div>

  <script>
    const PROFILE_HINTS = {
      'Siêu treo AFK': '1 nhân CPU · 1.5 GB RAM · 20 Hz · tắt âm thanh — Tối ưu treo 10–15 tab app nhẹ trên máy 32 GB RAM.',
      'Siêu nhẹ': '2 nhân CPU · 2 GB RAM · 30 Hz — Tiết kiệm RAM tối đa, phù hợp máy yếu hoặc chạy nhiều máy.',
      'Mượt': '4 nhân CPU · 3 GB RAM · 45 Hz — Cân bằng mượt mà và ổn định cho đa số ứng dụng hằng ngày.',
      'Chơi game': '6 nhân CPU · 4 GB RAM · 60 Hz — Hiệu năng cao, ưu tiên FPS ổn định cho game và app nặng.',
      'Tối đa': 'Dùng tối đa CPU / RAM khả dụng · 120 Hz — Dành cho máy cấu hình mạnh cần tốc độ tối đa.'
    };
    const GRAPHICS_HINTS = {
      'GPU của máy': 'Dùng card đồ họa máy tính qua OpenGL — Mượt và ổn định nhất, tránh lỗi treo game/màn hình trắng.',
      'Tự động': 'Để Android Emulator tự chọn chế độ đồ họa phù hợp với phần cứng máy tính.',
      'GPU của máy (Vulkan)': 'Bật thêm Vulkan cho game 3D mới (nếu gặp lỗi đen/treo trên một số card NVIDIA hãy đổi lại OpenGL).',
      'Tương thích (OpenGL)': 'Chế độ tương thích ANGLE — Dùng khi driver GPU cũ hoặc gặp lỗi hiển thị nhẹ.',
      'Kết xuất bằng CPU': 'Chạy hoàn toàn bằng CPU (SwiftShader) — Dùng khi máy không có card đồ họa hoặc lỗi driver.'
    };
    const CAT_HINTS = {
      phone: 'Dùng chung ảnh Android 14 · 0 MB tải thêm',
      tablet: 'Dùng chung ảnh Android 14 · 0 MB tải thêm · Giao diện Tablet ngang',
      android_tv: 'Tự động tải ảnh Android TV 14 chính chủ từ Google khi tạo lần đầu',
      google_tv: 'Tự động tải ảnh Google TV 14 chính chủ từ Google khi tạo lần đầu'
    };

    let STATE = null;
    let CATALOG = null;
    let expandedIndex = null;
    let activeFilter = 'all';
    let searchText = '';
    let isCreateSlide = false;
    let createCat = 'phone';
    let createModelId = '';
    let createLocation = '';
    let newAudioOn = true;
    let newRootOn = false;
    let proxyStatusMap = {};
    let compactStatusMap = {};
    let lastMachineDigest = '';

    function esc(s) {
      return String(s == null ? '' : s)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    function iconSvg(cat) {
      if (cat === 'tablet') return '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="5" width="18" height="14" rx="2.5"/><circle cx="18.5" cy="12" r="0.8" fill="currentColor"/></svg>';
      if (cat === 'android_tv' || cat === 'google_tv' || cat === 'tv') return '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="2.5" y="4.5" width="19" height="13" rx="2"/><path d="M8 20.5h8M12 17.5v3"/></svg>';
      return '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M11 18.5h2"/></svg>';
    }

    function catGroup(cat) {
      return (cat === 'android_tv' || cat === 'google_tv') ? 'tv' : cat;
    }

    function showModal({ title, desc, inputVal, placeholder, buttons }) {
      const bd = document.getElementById('modalBackdrop');
      document.getElementById('modalTitle').textContent = title || 'NLNDroid';
      document.getElementById('modalDesc').textContent = desc || '';
      const inp = document.getElementById('modalInput');
      if (inputVal !== undefined) {
        inp.style.display = 'block';
        inp.value = inputVal;
        inp.placeholder = placeholder || '';
        setTimeout(() => { inp.focus(); inp.select(); }, 30);
      } else {
        inp.style.display = 'none';
      }
      const act = document.getElementById('modalActions');
      act.innerHTML = '';
      (buttons || []).forEach(b => {
        const btn = document.createElement('button');
        btn.className = b.cls || 'glass-pill';
        btn.textContent = b.label;
        btn.onclick = () => {
          const val = inp.value;
          if (!b.keepOpen) bd.classList.remove('is-open');
          if (b.onClick) b.onClick(val);
        };
        act.appendChild(btn);
      });
      bd.classList.add('is-open');
    }

    function setSlide(toCreate) {
      isCreateSlide = toCreate;
      document.getElementById('slideTrack').classList.toggle('show-create', toCreate);
      document.getElementById('btnSlideIcon').textContent = toCreate ? '←' : '+';
      document.getElementById('btnSlideLabel').textContent = toCreate ? 'Danh sách máy' : 'Tạo máy mới';
      if (toCreate && STATE) {
        document.getElementById('newMachineName').value = `Máy ${STATE.next_index}`;
        createLocation = STATE.default_create_dir || '';
        document.getElementById('createLocText').textContent = createLocation;
        document.getElementById('newProfile').value = STATE.recommended_profile || 'Mượt';
        renderCreateCategories();
        renderCreateModels();
      }
    }

    function renderBanner() {
      const strip = document.getElementById('bannerStrip');
      const setup = STATE && STATE.sdk_setup;
      const notice = STATE && STATE.notice;
      const rail = document.getElementById('bannerProgressRail');
      const fill = document.getElementById('bannerProgressFill');
      const actBtn = document.getElementById('btnBannerAction');
      const closeBtn = document.getElementById('btnBannerClose');

      if (setup && setup.active) {
        strip.classList.add('is-visible');
        document.getElementById('bannerTitle').textContent = setup.title || 'Đang tải thành phần Android 14…';
        document.getElementById('bannerDetail').textContent = setup.detail || '';
        document.getElementById('bannerPercent').textContent = `${Math.round(setup.percent || 0)}%`;
        rail.style.display = 'block';
        fill.style.width = `${Math.max(2, Math.min(100, setup.percent || 0))}%`;
        actBtn.style.display = 'inline-flex';
        actBtn.textContent = 'Hủy tải';
        actBtn.onclick = () => window.pywebview.api.cancel_sdk_setup();
        closeBtn.style.display = 'none';
      } else if (notice && notice.text) {
        strip.classList.add('is-visible');
        document.getElementById('bannerTitle').textContent = notice.title || 'Thông báo';
        document.getElementById('bannerDetail').textContent = notice.text;
        document.getElementById('bannerPercent').textContent = '';
        rail.style.display = 'none';
        if (notice.action_label && notice.action_id) {
          actBtn.style.display = 'inline-flex';
          actBtn.textContent = notice.action_label;
          actBtn.onclick = () => window.pywebview.api.run_banner_action(notice.action_id);
        } else {
          actBtn.style.display = 'none';
        }
        closeBtn.style.display = 'inline-flex';
      } else {
        strip.classList.remove('is-visible');
      }
    }

    function renderList(force) {
      if (!STATE) return;
      const machines = STATE.machines || [];
      const runningCount = machines.filter(m => m.running).length;
      document.getElementById('deviceCountLabel').innerHTML =
        `${machines.length} máy ảo <span class="count-running">(${runningCount} đang chạy)</span>`;
      document.getElementById('totalDisk').textContent = STATE.total_disk_label || '0 GB';
      document.getElementById('sdkPathLabel').textContent = STATE.sdk_path || '';
      document.getElementById('versionLabel').textContent = `v${STATE.version || ''}`;
      document.getElementById('footerStatus').textContent = STATE.sdk_installed ? '● Sẵn sàng' : '● Chưa cài Android 14';
      document.getElementById('footerStatus').style.color = STATE.sdk_installed ? '#6ee7b7' : '#fcd34d';

      // Avoid clobbering focused inputs during background polling
      const activeEl = document.activeElement;
      const typingInsideList = activeEl && activeEl.closest && activeEl.closest('#machineList') && (activeEl.tagName === 'INPUT' || activeEl.tagName === 'SELECT');
      const digest = JSON.stringify({
        machines, expandedIndex, activeFilter, searchText, proxyStatusMap, compactStatusMap
      });
      if (!force && (typingInsideList || digest === lastMachineDigest)) return;
      lastMachineDigest = digest;

      const q = searchText.trim().toLowerCase();
      const filtered = machines.filter(m => {
        const okCat = activeFilter === 'all' || catGroup(m.category) === activeFilter;
        const okQ = !q || m.name.toLowerCase().includes(q) || m.model_label.toLowerCase().includes(q);
        return okCat && okQ;
      });

      const container = document.getElementById('machineList');
      if (!filtered.length) {
        container.innerHTML = `<div style="padding:36px;text-align:center;color:#94a3b8;">Không tìm thấy máy ảo nào phù hợp.</div>`;
        return;
      }

      container.innerHTML = filtered.map(m => {
        const isOpen = m.index === expandedIndex;
        const locked = m.running || m.busy;
        const pMsg = proxyStatusMap[m.index] || (m.proxy_mode === 'none' ? 'Chưa bật' : m.proxy_mode.toUpperCase());
        const cMsg = m.compact_msg || compactStatusMap[m.index] || '';
        const statusHtml = m.busy
          ? `<span class="status-busy">● Đang xử lý</span>`
          : (m.running ? `<span class="status-on">● Chạy</span>` : `<span class="status-off">Off</span>`);

        return `
          <div class="glass-card ${m.running ? 'is-running' : ''} ${isOpen ? 'is-expanded' : ''}">
            ${m.running ? '<div class="running-bar"></div>' : ''}
            <div class="machine-row" data-toggle-row="${m.index}">
              <div class="cell-device">
                <div class="dev-icon ${m.running ? 'is-running' : ''}">${iconSvg(m.category)}</div>
                <div style="min-width:0;">
                  <div class="dev-name">${esc(m.name)}</div>
                  <div class="dev-model">${esc(m.model_label)}</div>
                </div>
              </div>
              <div class="cell-android">
                <div>Android 14 · API 34</div>
                <div class="sub">${esc(m.resolution)}</div>
              </div>
              <div class="cell-badges">
                <span class="chip">${esc(m.profile)}</span>
                ${m.root_mode ? '<span class="chip chip-root">Root</span>' : ''}
                ${m.proxy_mode !== 'none' ? `<span class="chip chip-proxy">${esc(m.proxy_mode.toUpperCase())}</span>` : ''}
              </div>
              <div class="cell-disk">
                <div class="used">${esc(m.disk_used_label)}</div>
                <div class="cap">/ ${m.storage_gb} GB</div>
              </div>
              <div class="cell-status">${statusHtml}</div>
              <div class="cell-actions">
                <button data-play="${m.index}" ${m.busy ? 'disabled' : ''} title="${m.running ? 'Dừng máy này' : 'Khởi động máy này'}" class="${m.running ? 'glass-btn-stop icon-btn' : 'glass-btn-start'}">
                  ${m.running
                    ? '<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>'
                    : '<svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor"><path d="M8 5.14v14l11-7-11-7Z"/></svg>'}
                </button>
                <button data-expand="${m.index}" title="${isOpen ? 'Thu gọn cấu hình' : 'Mở cấu hình & thao tác'}" class="glass-pill btn-dots ${isOpen ? 'is-active' : ''}">
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><circle cx="6" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="18" cy="12" r="1.8"/></svg>
                </button>
              </div>
            </div>

            ${isOpen ? `
              <div class="glass-drawer">
                <div class="drawer-actions">
                  <div class="drawer-actions-left">
                    <button data-act="playstore" data-mid="${m.index}" ${(!m.running || m.busy) ? 'disabled' : ''} class="glass-pill">▶ Mở CH Play</button>
                    <button data-act="apk" data-mid="${m.index}" ${(!m.running || m.busy) ? 'disabled' : ''} class="glass-pill">↓ Cài APK</button>
                    <button data-act="compact" data-mid="${m.index}" ${m.busy ? 'disabled' : ''} class="glass-pill" style="color:#a7f3d0;border-color:rgba(52,211,153,0.4);">🗜 Thu gọn dung lượng</button>
                    <button data-act="clone" data-mid="${m.index}" ${(m.running || m.busy) ? 'disabled' : ''} class="glass-pill" style="color:#bae6fd;border-color:rgba(125,211,252,0.4);">⎘ Sao chép máy</button>
                    <button data-act="coldboot" data-mid="${m.index}" ${m.busy ? 'disabled' : ''} class="glass-pill">↻ Khởi động lại</button>
                    <button data-act="rename" data-mid="${m.index}" ${m.busy ? 'disabled' : ''} class="glass-pill">✎ Đổi tên</button>
                    <button data-act="shortcut" data-mid="${m.index}" ${m.busy ? 'disabled' : ''} class="glass-pill">+ Desktop</button>
                  </div>
                  <button data-act="delete" data-mid="${m.index}" ${(m.running || m.busy) ? 'disabled' : ''} class="glass-btn-stop pill-btn">✕ Xóa máy</button>
                </div>

                <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;">
                  <span class="drawer-status-line">${esc(m.status_title)} — ${esc(m.status_detail)}</span>
                  ${cMsg ? `<span style="font-size:11.5px;color:#6ee7b7;font-weight:600;">${esc(cMsg)}</span>` : ''}
                </div>

                <div class="settings-grid">
                  <div class="settings-col">
                    <div class="col-heading">Hiệu năng &amp; Đồ họa</div>

                    <div class="field-block">
                      <label class="field-label">Chế độ hiệu năng</label>
                      <select data-field="profile" data-mid="${m.index}" ${locked ? 'disabled' : ''} class="glass-input">
                        <option value="Siêu treo AFK" ${m.profile === 'Siêu treo AFK' ? 'selected' : ''}>Siêu treo AFK · 1 nhân · 1.5 GB RAM</option>
                        <option value="Siêu nhẹ" ${m.profile === 'Siêu nhẹ' ? 'selected' : ''}>Siêu nhẹ · 2 nhân · 2 GB RAM</option>
                        <option value="Mượt" ${m.profile === 'Mượt' ? 'selected' : ''}>Mượt · 4 nhân · 3 GB RAM · 45 Hz</option>
                        <option value="Chơi game" ${m.profile === 'Chơi game' ? 'selected' : ''}>Chơi game · 6 nhân · 4 GB RAM · 60 Hz</option>
                        <option value="Tối đa" ${m.profile === 'Tối đa' ? 'selected' : ''}>Tối đa · Toàn bộ CPU / RAM / 120 Hz</option>
                      </select>
                      <p class="field-hint">${esc(PROFILE_HINTS[m.profile] || '')}</p>
                    </div>

                    <div class="field-block">
                      <label class="field-label">Đồ họa</label>
                      <select data-field="graphics" data-mid="${m.index}" ${locked ? 'disabled' : ''} class="glass-input">
                        <option value="GPU của máy" ${m.graphics === 'GPU của máy' ? 'selected' : ''}>GPU của máy (OpenGL ổn định)</option>
                        <option value="Tự động" ${m.graphics === 'Tự động' ? 'selected' : ''}>Tự động</option>
                        <option value="GPU của máy (Vulkan)" ${m.graphics === 'GPU của máy (Vulkan)' ? 'selected' : ''}>GPU của máy (Vulkan)</option>
                        <option value="Tương thích (OpenGL)" ${m.graphics === 'Tương thích (OpenGL)' ? 'selected' : ''}>Tương thích (OpenGL)</option>
                        <option value="Kết xuất bằng CPU" ${m.graphics === 'Kết xuất bằng CPU' ? 'selected' : ''}>Kết xuất bằng CPU</option>
                      </select>
                      <p class="field-hint">${esc(GRAPHICS_HINTS[m.graphics] || '')}</p>
                    </div>

                    <div class="field-block">
                      <label class="field-label">Bộ nhớ trong (Ổ cứng máy ảo)</label>
                      <select data-field="storage_gb" data-mid="${m.index}" ${locked ? 'disabled' : ''} class="glass-input">
                        <option value="8" ${m.storage_gb == 8 ? 'selected' : ''}>8 GB — Nhẹ, dùng cho app cơ bản</option>
                        <option value="16" ${m.storage_gb == 16 ? 'selected' : ''}>16 GB (Khuyên dùng) — Thoải mái app &amp; game</option>
                        <option value="32" ${m.storage_gb == 32 ? 'selected' : ''}>32 GB — Cài nhiều game dung lượng lớn</option>
                        <option value="64" ${m.storage_gb == 64 ? 'selected' : ''}>64 GB — Tối đa cho kho app nặng</option>
                      </select>
                      <p class="field-hint">Mức trần tối đa — dùng tới đâu mới chiếm ổ cứng thật tới đó. Gỡ app xong bấm <strong>Thu gọn dung lượng</strong> để trả trống về ổ cứng mà vẫn giữ nguyên app &amp; tài khoản.</p>
                    </div>
                  </div>

                  <div class="settings-col right-col">
                    <div class="col-heading">Tiện ích &amp; Proxy riêng</div>

                    <div class="toggle-row">
                      <div>
                        <div class="toggle-title">Bật âm thanh</div>
                        <div class="toggle-sub">Xuất âm thanh Android ra loa máy tính (tắt để nhẹ máy hơn)</div>
                      </div>
                      <button data-toggle="audio" data-mid="${m.index}" ${locked ? 'disabled' : ''} type="button" class="toggle-track ${m.audio ? 'is-on' : ''}"><span class="toggle-thumb"></span></button>
                    </div>

                    <div class="toggle-row">
                      <div>
                        <div class="toggle-title">Bật Root (adb root / su)</div>
                        <div class="toggle-sub">Dùng ảnh Android 14 Google APIs chính chủ · Hỗ trợ app cần quyền Root</div>
                      </div>
                      <button data-toggle="root_mode" data-mid="${m.index}" ${(locked || m.is_tv) ? 'disabled' : ''} type="button" class="toggle-track ${m.root_mode ? 'is-on' : ''}"><span class="toggle-thumb"></span></button>
                    </div>

                    <div class="field-block" style="padding-top:8px;border-top:1px solid rgba(255,255,255,0.10);">
                      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
                        <label class="field-label">Proxy riêng cho máy này</label>
                        <span style="font-size:11px;color:#6ee7b7;font-weight:600;">${esc(pMsg)}</span>
                      </div>
                      <div class="proxy-row">
                        <select data-field="proxy_mode" data-mid="${m.index}" ${locked ? 'disabled' : ''} class="glass-input">
                          <option value="none" ${m.proxy_mode === 'none' ? 'selected' : ''}>Không dùng</option>
                          <option value="http" ${m.proxy_mode === 'http' ? 'selected' : ''}>HTTP</option>
                          <option value="socks5" ${m.proxy_mode === 'socks5' ? 'selected' : ''}>SOCKS5</option>
                        </select>
                        <input data-field="proxy_address" data-mid="${m.index}" ${locked ? 'disabled' : ''} type="text" value="${esc(m.proxy_address)}" placeholder="host:port hoặc host:port:user:pass" class="glass-input">
                        <button data-act="test_proxy" data-mid="${m.index}" class="glass-pill" style="color:#a5f3fc;padding:6px 11px;">Test IP</button>
                      </div>
                      <p class="field-hint">${locked ? 'Dừng máy ảo này trước khi thay đổi cấu hình, Root hoặc Proxy.' : 'Mỗi máy ảo chạy 1 IP riêng biệt — tự động lưu khi chỉnh.'}</p>
                    </div>
                  </div>
                </div>
              </div>
            ` : ''}
          </div>
        `;
      }).join('');

      bindListEvents(container);
    }

    function bindListEvents(container) {
      container.querySelectorAll('[data-toggle-row]').forEach(row => {
        row.addEventListener('click', (e) => {
          if (e.target.closest('[data-play]')) return;
          const idx = Number(row.dataset.toggleRow);
          expandedIndex = (expandedIndex === idx) ? null : idx;
          renderList(true);
        });
      });

      container.querySelectorAll('[data-play]').forEach(btn => {
        btn.addEventListener('click', async (e) => {
          e.stopPropagation();
          const idx = Number(btn.dataset.play);
          const m = (STATE.machines || []).find(x => x.index === idx);
          if (!m) return;
          if (m.running) await window.pywebview.api.stop_machine(idx);
          else await window.pywebview.api.start_machine(idx, false);
          refreshState(true);
        });
      });

      container.querySelectorAll('[data-field]').forEach(el => {
        el.addEventListener('change', async () => {
          const idx = Number(el.dataset.mid);
          const field = el.dataset.field;
          const val = field === 'storage_gb' ? Number(el.value) : el.value;
          await window.pywebview.api.update_machine(idx, { [field]: val });
          refreshState(true);
        });
      });

      container.querySelectorAll('[data-toggle]').forEach(btn => {
        btn.addEventListener('click', async () => {
          const idx = Number(btn.dataset.mid);
          const field = btn.dataset.toggle;
          const m = (STATE.machines || []).find(x => x.index === idx);
          if (!m) return;
          await window.pywebview.api.update_machine(idx, { [field]: !m[field] });
          refreshState(true);
        });
      });

      container.querySelectorAll('[data-act]').forEach(btn => {
        btn.addEventListener('click', async () => {
          const act = btn.dataset.act;
          const idx = Number(btn.dataset.mid);
          const m = (STATE.machines || []).find(x => x.index === idx);
          if (!m) return;
          if (act === 'playstore') {
            await window.pywebview.api.open_store(idx);
          } else if (act === 'apk') {
            await window.pywebview.api.install_apk(idx);
          } else if (act === 'coldboot') {
            await window.pywebview.api.start_machine(idx, true);
          } else if (act === 'shortcut') {
            await window.pywebview.api.create_shortcut(idx);
          } else if (act === 'compact') {
            compactStatusMap[idx] = 'Đang thu gọn đĩa ảo (giữ nguyên dữ liệu)…';
            renderList(true);
            const res = await window.pywebview.api.compact_machine(idx);
            compactStatusMap[idx] = (res && res.message) ? res.message : '';
            refreshState(true);
          } else if (act === 'clone') {
            showModal({
              title: `Sao chép máy "${m.name}"`,
              desc: 'Nhập số lượng bản sao muốn tạo (1–20).\nMỗi bản sao giữ nguyên toàn bộ app & dữ liệu nhưng có Serial/IMEI/SIM và cổng ADB riêng biệt.\nLưu ý: dung lượng ổ đĩa sẽ nhân theo số bản sao (bỏ qua snapshot cũ).',
              inputVal: '1',
              placeholder: 'Số lượng (VD: 3)',
              buttons: [
                { label: 'Hủy', cls: 'glass-pill' },
                {
                  label: 'Bắt đầu sao chép',
                  cls: 'glass-btn-primary',
                  onClick: async (val) => {
                    const count = Math.floor(Number(val));
                    if (!Number.isFinite(count) || count < 1 || count > 20) {
                      return showModal({ title: 'Số lượng không hợp lệ', desc: 'Hãy nhập số nguyên từ 1 đến 20.' });
                    }
                    const res = await window.pywebview.api.clone_machine(idx, count);
                    if (!res || !res.ok) {
                      showModal({ title: 'Không sao chép được', desc: (res && res.error) || 'Lỗi không xác định.' });
                    }
                    refreshState(true);
                  }
                }
              ]
            });
          } else if (act === 'test_proxy') {
            const addrEl = container.querySelector(`input[data-field="proxy_address"][data-mid="${idx}"]`);
            const modeEl = container.querySelector(`select[data-field="proxy_mode"][data-mid="${idx}"]`);
            if (addrEl && modeEl) {
              await window.pywebview.api.update_machine(idx, {
                proxy_mode: modeEl.value,
                proxy_address: addrEl.value
              });
            }
            proxyStatusMap[idx] = 'Đang kiểm tra…';
            renderList(true);
            const res = await window.pywebview.api.test_proxy(idx);
            proxyStatusMap[idx] = (res && res.message) ? res.message : 'Lỗi kiểm tra';
            renderList(true);
          } else if (act === 'rename') {
            showModal({
              title: 'Đổi tên máy ảo',
              desc: `Nhập tên mới cho máy "${m.name}":`,
              inputVal: m.name,
              placeholder: 'Tên máy ảo…',
              buttons: [
                { label: 'Hủy', cls: 'glass-pill' },
                {
                  label: 'Lưu tên',
                  cls: 'glass-btn-primary',
                  onClick: async (val) => {
                    if (val && val.trim()) {
                      await window.pywebview.api.rename_machine(idx, val.trim());
                      refreshState(true);
                    }
                  }
                }
              ]
            });
          } else if (act === 'delete') {
            showModal({
              title: `Xóa máy "${m.name}"?`,
              desc: 'Toàn bộ ứng dụng, tài khoản và dữ liệu bên trong máy ảo này sẽ bị xóa vĩnh viễn để giải phóng dung lượng ổ cứng.',
              buttons: [
                { label: 'Hủy', cls: 'glass-pill' },
                {
                  label: 'Xóa vĩnh viễn',
                  cls: 'glass-btn-stop pill-btn',
                  onClick: async () => {
                    await window.pywebview.api.delete_machine(idx);
                    if (expandedIndex === idx) expandedIndex = null;
                    refreshState(true);
                  }
                }
              ]
            });
          }
          refreshState(true);
        });
      });
    }

    function renderCreateCategories() {
      const cats = (CATALOG && CATALOG.categories) || (STATE && STATE.categories);
      if (!cats) return;
      const row = document.getElementById('createCatRow');
      row.innerHTML = cats.map(c => `
        <button data-cat="${c.id}" class="glass-pill ${c.id === createCat ? 'is-active' : ''}">${esc(c.label)} (${c.count})</button>
      `).join('');
      row.querySelectorAll('[data-cat]').forEach(b => {
        b.addEventListener('click', () => {
          createCat = b.dataset.cat;
          createModelId = '';
          renderCreateCategories();
          renderCreateModels();
        });
      });
      const models = (CATALOG && CATALOG.models) || [];
      const total = models.length || 122;
      document.getElementById('createCountBadge').textContent = `${total} dòng máy · Fake đầy đủ`;
    }

    function renderCreateModels() {
      const models = (CATALOG && CATALOG.models) || (STATE && STATE.models);
      if (!models) return;
      document.getElementById('createCatHint').textContent = CAT_HINTS[createCat] || '';
      const q = document.getElementById('modelSearch').value.trim().toLowerCase();
      const items = models.filter(m =>
        m.category === createCat && (!q || m.label.toLowerCase().includes(q) || m.manufacturer.toLowerCase().includes(q))
      );
      if (!items.some(m => m.id === createModelId)) {
        createModelId = items.length ? items[0].id : '';
      }
      const picked = items.find(m => m.id === createModelId);
      document.getElementById('pickedModelSummary').textContent = picked ? picked.label : '—';

      const grid = document.getElementById('createModelGrid');
      grid.innerHTML = items.map(item => {
        const sel = item.id === createModelId;
        return `
          <button data-model-id="${esc(item.id)}" class="glass-card model-item ${sel ? 'is-expanded' : ''}">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;">
              <span style="font-size:12.5px;font-weight:600;color:#ffffff;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(item.name)}</span>
              ${sel ? '<span style="font-size:10.5px;color:#7dd3fc;font-weight:700;flex-shrink:0;">✓ Chọn</span>' : ''}
            </div>
            <div style="font-size:11px;color:#94a3b8;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:2px;">
              ${esc(item.manufacturer)}${item.code ? ' · ' + esc(item.code) : ''} · ${item.width}×${item.height}
            </div>
          </button>
        `;
      }).join('');

      grid.querySelectorAll('[data-model-id]').forEach(btn => {
        btn.addEventListener('click', () => {
          createModelId = btn.dataset.modelId;
          renderCreateModels();
        });
      });
    }

    let refreshing = false;
    async function refreshState(force) {
      if (!window.pywebview || !window.pywebview.api || refreshing) return;
      refreshing = true;
      try {
        if (!CATALOG) {
          CATALOG = await window.pywebview.api.get_catalog();
        }
        STATE = await window.pywebview.api.get_state();
        if (expandedIndex === null && STATE.machines && STATE.machines.length === 1) {
          expandedIndex = STATE.machines[0].index;
        }
        renderBanner();
        renderList(force);
        if (document.getElementById('opsBackdrop').classList.contains('is-open')) {
          refreshOpsPanel(false);
        }
        if (STATE.pending_update_prompt) {
          const rel = STATE.pending_update_prompt;
          await window.pywebview.api.ack_update_prompt(rel.version);
          showModal({
            title: `Có phiên bản NLNDroid mới: ${rel.version}`,
            desc: (rel.notes || 'Đã có bản cập nhật mới với nhiều cải tiến và sửa lỗi.') + '\n\nBạn có muốn tải và cập nhật ngay không?',
            buttons: [
              { label: 'Để sau', cls: 'glass-pill' },
              {
                label: 'Cập nhật ngay',
                cls: 'glass-btn-primary',
                onClick: () => window.pywebview.api.install_update()
              }
            ]
          });
        }
      } catch (err) {
        console.error(err);
      } finally {
        refreshing = false;
      }
    }

    // Static event listeners
    document.getElementById('btnToggleSlide').addEventListener('click', () => setSlide(!isCreateSlide));
    document.getElementById('btnCreateBack').addEventListener('click', () => setSlide(false));
    document.getElementById('btnCancelCreate').addEventListener('click', () => setSlide(false));
    document.getElementById('btnBannerClose').addEventListener('click', async () => {
      await window.pywebview.api.clear_notice();
      refreshState(true);
    });
    document.getElementById('btnPickSdk').addEventListener('click', async () => {
      await window.pywebview.api.pick_sdk();
      refreshState(true);
    });
    document.getElementById('btnOpenLog').addEventListener('click', async () => {
      await window.pywebview.api.open_log(expandedIndex || 0);
    });
    document.getElementById('btnOpenGuide').addEventListener('click', async () => {
      await window.pywebview.api.open_guide();
    });
    document.getElementById('btnCheckUpdate').addEventListener('click', async () => {
      await window.pywebview.api.check_updates_manual();
      refreshState(true);
    });

    // ---- Treo nhiều tab / Macro / Multi-Sync JS controller ----
    let opsSelectedBatch = new Set();
    let opsSelectedMacroTargets = new Set();
    let opsSelectedSlaves = new Set();
    let macroList = [];
    let editingSteps = [];
    let opsLastMachineSig = '';

    function setOpsTab(tabId) {
      document.querySelectorAll('.ops-tab').forEach(b => b.classList.toggle('is-active', b.dataset.opstab === tabId));
      document.querySelectorAll('.ops-pane').forEach(p => p.classList.toggle('is-active', p.dataset.opspane === tabId));
    }

    document.getElementById('btnOpenOps').addEventListener('click', () => {
      document.getElementById('opsBackdrop').classList.add('is-open');
      refreshOpsPanel(true);
    });
    document.getElementById('btnCloseOps').addEventListener('click', () => {
      document.getElementById('opsBackdrop').classList.remove('is-open');
    });
    document.querySelectorAll('.ops-tab').forEach(b => {
      b.addEventListener('click', () => setOpsTab(b.dataset.opstab));
    });

    function stepLabel(s) {
      if (s.action === 'tap') return `Tap (${s.x}, ${s.y}) · chờ ${s.wait_ms} ms`;
      if (s.action === 'swipe') return `Swipe (${s.x1},${s.y1}) → (${s.x2},${s.y2}) · ${s.duration_ms}ms · chờ ${s.wait_ms} ms`;
      if (s.action === 'text') return `Gửi chữ: "${s.text}" · chờ ${s.wait_ms} ms`;
      if (s.action === 'key') return `Phím keycode=${s.keycode} · chờ ${s.wait_ms} ms`;
      return `Chờ ${s.wait_ms} ms`;
    }

    function renderMacroSteps() {
      document.getElementById('macroStepCount').textContent = editingSteps.length;
      const box = document.getElementById('macroStepsList');
      if (!editingSteps.length) {
        box.innerHTML = '<div style="font-size:12px;color:#94a3b8;padding:8px;">Chưa có bước nào. Hãy bấm "Bắt đầu ghi (ADB)" hoặc thêm bước thủ công.</div>';
        return;
      }
      box.innerHTML = editingSteps.map((s, i) => `
        <div class="ops-step">
          <span><strong style="color:#67e8f9;">#${i + 1}</strong> ${esc(stepLabel(s))}</span>
          <button data-delstep="${i}" class="glass-pill" style="padding:2px 8px;font-size:11px;color:#fda4af;">Xóa</button>
        </div>
      `).join('');
      box.querySelectorAll('[data-delstep]').forEach(btn => {
        btn.addEventListener('click', () => {
          editingSteps.splice(Number(btn.dataset.delstep), 1);
          renderMacroSteps();
        });
      });
    }

    function renderMacroSelect(preserveName) {
      const sel = document.getElementById('macroSelect');
      const cur = preserveName || sel.value;
      sel.innerHTML = '<option value="">-- Chọn macro --</option>' + macroList.map(m =>
        `<option value="${esc(m.name)}" ${m.name === cur ? 'selected' : ''}>${esc(m.name)} (${m.steps.length} bước)</option>`
      ).join('');
    }

    async function refreshOpsPanel(force) {
      if (!window.pywebview || !window.pywebview.api) return;
      const info = await window.pywebview.api.get_ops_state();
      if (!info) return;
      const freeGb = (info.ram_free_mb / 1024).toFixed(1);
      const totalGb = (info.ram_total_mb / 1024).toFixed(1);
      const estAfk = Math.max(0, Math.floor((info.ram_free_mb - 1536) / 1536));
      document.getElementById('opsRamInfo').innerHTML =
        `<span>RAM trống: <strong style="color:#67e8f9;">${freeGb} GB</strong> / ${totalGb} GB · Đang chạy: <strong style="color:#34d399;">${info.running_count}</strong> tab</span>` +
        `<span style="color:#fcd34d;">Ước tính mở thêm: ~${estAfk} tab Siêu treo AFK (1.5 GB/tab)</span>`;

      const machines = (STATE && STATE.machines) ? STATE.machines : [];
      const sig = machines.map(m => `${m.index}:${m.name}:${m.running?1:0}`).join('|');
      if (force || sig !== opsLastMachineSig) {
        opsLastMachineSig = sig;
        const renderCheckGrid = (elId, setRef, attr) => {
          const el = document.getElementById(elId);
          el.innerHTML = machines.map(m => `
            <label class="ops-mitem ${m.running ? 'is-on' : ''}">
              <input type="checkbox" data-${attr}="${m.index}" ${setRef.has(m.index) ? 'checked' : ''}>
              <span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(m.name)}</span>
              <span style="font-size:10.5px;color:${m.running ? '#34d399' : '#94a3b8'};">${m.running ? 'Chạy' : 'Tắt'}</span>
            </label>
          `).join('') || '<div style="font-size:12px;color:#94a3b8;">Chưa có máy ảo nào.</div>';
          el.querySelectorAll(`[data-${attr}]`).forEach(cb => {
            cb.addEventListener('change', () => {
              const id = Number(cb.dataset[attr]);
              if (cb.checked) setRef.add(id); else setRef.delete(id);
            });
          });
        };
        renderCheckGrid('batchMachineGrid', opsSelectedBatch, 'batchid');
        renderCheckGrid('macroTargetGrid', opsSelectedMacroTargets, 'mtarget');
        renderCheckGrid('syncSlaveGrid', opsSelectedSlaves, 'slaveid');

        const runningOpts = machines.filter(m => m.running).map(m => `<option value="${m.index}">${esc(m.name)}</option>`).join('') || '<option value="">(Chưa có máy chạy)</option>';
        const recSel = document.getElementById('macroRecMachine');
        const oldRec = recSel.value;
        recSel.innerHTML = runningOpts;
        if (oldRec) recSel.value = oldRec;
        const masSel = document.getElementById('syncMasterSelect');
        const oldMas = masSel.value;
        masSel.innerHTML = runningOpts;
        if (oldMas) masSel.value = oldMas;
      }

      if (force) {
        macroList = info.macros || [];
        renderMacroSelect();
      }

      // Live recorder status
      const rec = info.recorder || {};
      const recTxt = rec.error ? `Lỗi: ${rec.error}` : (rec.active ? `● Đang ghi (${rec.step_count} bước)… hãy thao tác trên cửa sổ máy ảo.` : '');
      document.getElementById('macroRecStatus').textContent = recTxt;

      // Live macro runners status
      const runMap = info.runners || {};
      const runParts = Object.entries(runMap).filter(([, s]) => s.running || s.error).map(([idx, s]) => {
        const m = machines.find(x => String(x.index) === idx);
        const nm = m ? m.name : `Máy ${idx}`;
        if (s.error) return `${nm}: lỗi (${s.error})`;
        const lp = s.loops_target > 0 ? `${s.loop_done}/${s.loops_target}` : `${s.loop_done}/∞`;
        return `${nm}: ${s.macro_name} · vòng ${lp} · bước ${s.step_idx}/${s.total_steps}`;
      });
      document.getElementById('macroRunStatus').textContent = runParts.length ? runParts.join(' | ') : 'Không có macro nào đang chạy.';

      // Live sync status
      const sync = info.sync || {};
      document.getElementById('syncStatus').textContent = sync.error
        ? `Lỗi: ${sync.error}`
        : (sync.active ? `● Đang đồng bộ (${sync.events_synced} thao tác · ${sync.last_event})` : 'Đang tắt');
    }

    document.getElementById('batchSelAll').addEventListener('click', () => {
      ((STATE && STATE.machines) || []).forEach(m => opsSelectedBatch.add(m.index));
      refreshOpsPanel(true);
    });
    document.getElementById('batchSelOff').addEventListener('click', () => {
      opsSelectedBatch.clear();
      ((STATE && STATE.machines) || []).filter(m => !m.running).forEach(m => opsSelectedBatch.add(m.index));
      refreshOpsPanel(true);
    });
    document.getElementById('batchSelOn').addEventListener('click', () => {
      opsSelectedBatch.clear();
      ((STATE && STATE.machines) || []).filter(m => m.running).forEach(m => opsSelectedBatch.add(m.index));
      refreshOpsPanel(true);
    });
    document.getElementById('batchSelNone').addEventListener('click', () => {
      opsSelectedBatch.clear();
      refreshOpsPanel(true);
    });
    document.getElementById('btnBatchStart').addEventListener('click', async () => {
      const ids = Array.from(opsSelectedBatch);
      const delay = Number(document.getElementById('batchDelaySec').value || 4);
      const res = await window.pywebview.api.batch_start_machines(ids, delay);
      document.getElementById('batchMsg').textContent = res.message || '';
      refreshState(true);
    });
    document.getElementById('btnBatchStop').addEventListener('click', async () => {
      const ids = Array.from(opsSelectedBatch);
      const res = await window.pywebview.api.batch_stop_machines(ids);
      document.getElementById('batchMsg').textContent = res.message || '';
      refreshState(true);
    });
    document.getElementById('btnTileWindows').addEventListener('click', async () => {
      const cols = Number(document.getElementById('tileCols').value || 0);
      const scale = Number(document.getElementById('tileScale').value || 0.88);
      const res = await window.pywebview.api.tile_windows(cols, scale);
      document.getElementById('tileMsg').textContent = res.message || '';
    });
    document.getElementById('btnMinimizeAll').addEventListener('click', async () => {
      const res = await window.pywebview.api.windows_visibility(true);
      document.getElementById('tileMsg').textContent = res.message || '';
    });
    document.getElementById('btnRestoreAll').addEventListener('click', async () => {
      const res = await window.pywebview.api.windows_visibility(false);
      document.getElementById('tileMsg').textContent = res.message || '';
    });

    // Macro UI handlers
    document.getElementById('stepType').addEventListener('change', (e) => {
      const t = e.target.value;
      document.getElementById('stepA').style.display = (t === 'wait') ? 'none' : '';
      document.getElementById('stepB').style.display = (t === 'tap' || t === 'swipe') ? '' : 'none';
      document.getElementById('stepC').style.display = (t === 'swipe') ? '' : 'none';
      document.getElementById('stepD').style.display = (t === 'swipe') ? '' : 'none';
      document.getElementById('stepDur').style.display = (t === 'swipe') ? '' : 'none';
      document.getElementById('stepA').placeholder = t === 'text' ? 'Nội dung' : (t === 'key' ? 'Keycode (3/4/66)' : 'x');
    });
    document.getElementById('btnStepAdd').addEventListener('click', () => {
      const t = document.getElementById('stepType').value;
      const a = document.getElementById('stepA').value;
      const b = document.getElementById('stepB').value;
      const wait_ms = Number(document.getElementById('stepWait').value || 500);
      if (t === 'tap') editingSteps.push({ action: 'tap', x: Number(a || 0), y: Number(b || 0), wait_ms });
      else if (t === 'swipe') editingSteps.push({
        action: 'swipe',
        x1: Number(a || 0), y1: Number(b || 0),
        x2: Number(document.getElementById('stepC').value || 0),
        y2: Number(document.getElementById('stepD').value || 0),
        duration_ms: Number(document.getElementById('stepDur').value || 300),
        wait_ms,
      });
      else if (t === 'text') editingSteps.push({ action: 'text', text: a, wait_ms });
      else if (t === 'key') editingSteps.push({ action: 'key', keycode: Number(a || 4), wait_ms });
      else editingSteps.push({ action: 'wait', wait_ms });
      renderMacroSteps();
    });
    document.getElementById('btnMacroClearSteps').addEventListener('click', () => {
      editingSteps = [];
      renderMacroSteps();
    });
    document.getElementById('macroSelect').addEventListener('change', (e) => {
      const name = e.target.value;
      const found = macroList.find(m => m.name === name);
      if (found) {
        document.getElementById('macroNameInput').value = found.name;
        editingSteps = JSON.parse(JSON.stringify(found.steps || []));
        renderMacroSteps();
      }
    });
    document.getElementById('btnMacroNew').addEventListener('click', () => {
      document.getElementById('macroSelect').value = '';
      document.getElementById('macroNameInput').value = '';
      editingSteps = [];
      renderMacroSteps();
    });
    document.getElementById('btnMacroSave').addEventListener('click', async () => {
      const name = document.getElementById('macroNameInput').value.trim();
      const res = await window.pywebview.api.save_macro(name, editingSteps);
      if (!res.ok) return showModal({ title: 'Lỗi lưu macro', desc: res.error || '' });
      macroList = res.macros || [];
      renderMacroSelect(name);
      document.getElementById('macroRunStatus').textContent = `Đã lưu macro "${name}".`;
    });
    document.getElementById('btnMacroDelete').addEventListener('click', async () => {
      const name = document.getElementById('macroSelect').value || document.getElementById('macroNameInput').value.trim();
      if (!name) return;
      const res = await window.pywebview.api.delete_macro(name);
      macroList = res.macros || [];
      editingSteps = [];
      document.getElementById('macroNameInput').value = '';
      renderMacroSelect('');
      renderMacroSteps();
    });
    document.getElementById('btnMacroRecStart').addEventListener('click', async () => {
      const mid = Number(document.getElementById('macroRecMachine').value || 0);
      const res = await window.pywebview.api.start_macro_record(mid);
      document.getElementById('macroRecStatus').textContent = res.ok ? '● Đang ghi thao tác trên máy ảo…' : (res.error || 'Không ghi được.');
    });
    document.getElementById('btnMacroRecStop').addEventListener('click', async () => {
      const res = await window.pywebview.api.stop_macro_record();
      if (res.steps && res.steps.length) {
        editingSteps = res.steps;
        renderMacroSteps();
      }
      document.getElementById('macroRecStatus').textContent = `Đã dừng ghi (${(res.steps || []).length} bước).`;
    });
    document.getElementById('btnMacroPlay').addEventListener('click', async () => {
      const name = document.getElementById('macroNameInput').value.trim() || document.getElementById('macroSelect').value;
      const targets = Array.from(opsSelectedMacroTargets);
      const res = await window.pywebview.api.start_macro_play(
        name,
        editingSteps,
        targets,
        Number(document.getElementById('macroLoops').value || 0),
        Number(document.getElementById('macroDelayJit').value || 0),
        Number(document.getElementById('macroCoordJit').value || 0),
      );
      if (!res.ok) document.getElementById('macroRunStatus').textContent = res.error || 'Không chạy được.';
      refreshOpsPanel(false);
    });
    document.getElementById('btnMacroStopAll').addEventListener('click', async () => {
      await window.pywebview.api.stop_all_macros();
      refreshOpsPanel(false);
    });

    // Multi-Sync UI handlers
    document.getElementById('btnSyncStart').addEventListener('click', async () => {
      const masterId = Number(document.getElementById('syncMasterSelect').value || 0);
      const slaveIds = Array.from(opsSelectedSlaves);
      const res = await window.pywebview.api.start_sync(
        masterId,
        slaveIds,
        Number(document.getElementById('syncDelayJit').value || 0),
        Number(document.getElementById('syncCoordJit').value || 0),
      );
      if (!res.ok) document.getElementById('syncStatus').textContent = res.error || 'Không bật được.';
      else refreshOpsPanel(false);
    });
    document.getElementById('btnSyncStop').addEventListener('click', async () => {
      await window.pywebview.api.stop_sync();
      refreshOpsPanel(false);
    });
    document.querySelectorAll('[data-synckey]').forEach(btn => {
      btn.addEventListener('click', async () => {
        await window.pywebview.api.sync_send_key(Number(btn.dataset.synckey));
      });
    });
    document.getElementById('btnSyncSendText').addEventListener('click', async () => {
      const t = document.getElementById('syncTextInput').value;
      if (t) await window.pywebview.api.sync_send_text(t);
    });
    renderMacroSteps();

    document.querySelectorAll('#filterBar button').forEach(btn => {
      btn.addEventListener('click', () => {
        activeFilter = btn.dataset.filter;
        document.querySelectorAll('#filterBar button').forEach(b => b.classList.toggle('is-active', b === btn));
        renderList(true);
      });
    });
    document.getElementById('machineSearch').addEventListener('input', (e) => {
      searchText = e.target.value;
      renderList(true);
    });
    document.getElementById('modelSearch').addEventListener('input', () => renderCreateModels());

    document.getElementById('newToggleAudio').addEventListener('click', () => {
      newAudioOn = !newAudioOn;
      document.getElementById('newToggleAudio').classList.toggle('is-on', newAudioOn);
    });
    document.getElementById('newToggleRoot').addEventListener('click', () => {
      newRootOn = !newRootOn;
      document.getElementById('newToggleRoot').classList.toggle('is-on', newRootOn);
    });
    document.getElementById('btnPickCreateLoc').addEventListener('click', async () => {
      const picked = await window.pywebview.api.pick_create_location();
      if (picked) {
        createLocation = picked;
        document.getElementById('createLocText').textContent = picked;
      }
    });
    document.getElementById('btnConfirmCreate').addEventListener('click', async () => {
      if (!createModelId) return;
      const payload = {
        name: document.getElementById('newMachineName').value.trim(),
        model_id: createModelId,
        profile: document.getElementById('newProfile').value,
        graphics: document.getElementById('newGraphics').value,
        storage_gb: Number(document.getElementById('newStorageGb').value || 16),
        audio: newAudioOn,
        root_mode: newRootOn,
        proxy_mode: document.getElementById('newProxyMode').value,
        proxy_address: document.getElementById('newProxyAddr').value.trim(),
        avd_home: createLocation
      };
      const res = await window.pywebview.api.create_machine(payload);
      if (res && res.ok) {
        expandedIndex = res.index;
        setSlide(false);
        refreshState(true);
      } else if (res && res.error) {
        showModal({ title: 'Không tạo được máy', desc: res.error, buttons: [{ label: 'Đóng', cls: 'glass-btn-primary' }] });
      }
    });

    window.addEventListener('pywebviewready', () => {
      refreshState(true);
      setInterval(() => refreshState(false), 1200);
    });
  </script>
</body>
</html>
'''


class LiquidGlassBridge:
    """Thread-safe bridge between Liquid Glass WebView UI and NLNDroid core backend."""

    def __init__(self, core, requested_machine=None, auto_setup=False):
        self.core = core
        self._window = None
        self.lock = threading.RLock()
        self.work = concurrent.futures.ThreadPoolExecutor(max_workers=6)
        self.sdk = core.find_sdk()
        self.machines, self.next_index, self.deleting = core.load_machines(self.sdk)
        self.analytics = core.AppAnalytics(core.DATA, core.APP_VERSION)
        self.notice = None
        self.sdk_setup_active = False
        self.sdk_setup_title = ''
        self.sdk_setup_detail = ''
        self.sdk_setup_percent = 0.0
        self.sdk_setup_cancel = threading.Event()
        self.update_release = None
        self.pending_update_prompt = None
        self.update_prompted_version = None
        self.update_installer = None
        self.closing = False
        self.stop_poll = threading.Event()
        self._disk_cache = {}
        self._compact_msg = {}
        self.requested_machine = requested_machine
        self.auto_setup = auto_setup
        self._macro_store = macro_engine.MacroStore(core.DATA / 'macros.json')
        self._macro_recorder = macro_engine.MacroRecorder()
        self._macro_runner = macro_engine.MacroRunner()
        self._sync_ctrl = macro_engine.MultiSyncController()
        self._batch_cancel = threading.Event()

        self.models_catalog = [
            {
                'id': model_id,
                'name': m.name,
                'code': m.code,
                'label': m.label,
                'manufacturer': m.manufacturer,
                'category': m.category,
                'width': m.width,
                'height': m.height,
            }
            for model_id, m in core.DEVICE_MODELS.items()
        ]
        self.categories_catalog = [
            {
                'id': cid,
                'label': clabel,
                'count': sum(1 for m in core.DEVICE_MODELS.values() if m.category == cid),
            }
            for cid, clabel in core.DEVICE_CATEGORIES
        ]

    def attach_window(self, window):
        self._window = window

    def start_background_services(self):
        threading.Thread(
            target=lambda: self.analytics.track(
                'app_open',
                weak_host=self.core.is_weak_host(),
                machine_count=len(self.machines),
                sdk_installed=self.core.Android(self.sdk).installed,
                installed_build=self.core.Window.find_uninstaller() is not None,
            ),
            daemon=True,
        ).start()
        threading.Thread(target=self._disk_scan_loop, daemon=True).start()
        threading.Thread(target=self._poll_loop, daemon=True).start()
        if self.auto_setup and not self.core.Android(self.sdk).installed:
            threading.Thread(target=self._start_sdk_setup, args=(True, 'playstore'), daemon=True).start()
        elif self.requested_machine is not None:
            threading.Thread(target=self._open_requested, args=(self.requested_machine,), daemon=True).start()
        threading.Timer(2.5, lambda: self._check_updates(silent=True)).start()

    def _disk_scan_loop(self):
        while not self.closing:
            with self.lock:
                snapshot = list(self.machines)
            for m in snapshot:
                if self.closing:
                    return
                used = m.disk_usage_bytes()
                with self.lock:
                    self._disk_cache[m.index] = (time.monotonic(), used)
            if self.stop_poll.wait(12.0):
                break

    def get_catalog(self):
        return {
            'models': self.models_catalog,
            'categories': self.categories_catalog,
        }

    def _open_requested(self, index):
        time.sleep(0.4)
        self.start_machine(index, False)

    def _find_machine(self, index):
        for m in self.machines:
            if m.index == index:
                return m
        return None

    def _save_machines(self):
        data = {
            'next_index': self.next_index,
            'deleting': sorted(self.deleting),
            'machines': [m.settings() for m in self.machines],
        }
        deleting_names = {
            str(idx): entry.name
            for idx, entry in self.deleting.items()
            if entry.name != f'Máy {idx}'
        }
        if deleting_names:
            data['deleting_names'] = deleting_names
        deleting_storage = {
            str(idx): {'avd_home': str(entry.home), 'key': entry.key}
            for idx, entry in self.deleting.items()
            if entry.home != self.core.AVDS
        }
        if deleting_storage:
            data['deleting_storage'] = deleting_storage
        self.core.write_text(self.core.MACHINES, json.dumps(data, ensure_ascii=False, indent=2))

    def _set_notice(self, title, text, action_label=None, action_id=None):
        with self.lock:
            self.notice = {
                'title': title,
                'text': text,
                'action_label': action_label,
                'action_id': action_id,
            }

    def clear_notice(self):
        with self.lock:
            self.notice = None
        return {'ok': True}

    def run_banner_action(self, action_id):
        if action_id == 'install_update':
            return self.install_update()
        if action_id == 'setup_sdk':
            threading.Thread(target=self._start_sdk_setup, args=(False, 'playstore'), daemon=True).start()
        return {'ok': True}

    def _is_sdk_installed(self):
        return (
            (self.sdk / 'emulator' / f'emulator{self.core.EXE_SUFFIX}').is_file()
            and (self.sdk / 'platform-tools' / f'adb{self.core.EXE_SUFFIX}').is_file()
            and (self.sdk / self.core.IMAGE / 'system.img').is_file()
        )

    def get_state(self):
        with self.lock:
            total_bytes = 0
            any_disk_ready = False
            machine_rows = []
            for m in self.machines:
                cached = self._disk_cache.get(m.index)
                if cached is not None:
                    used = cached[1]
                    total_bytes += used
                    any_disk_ready = True
                    used_label = f'{used / (1024 ** 3):.1f} GB'
                else:
                    used_label = '…'
                prof = self.core.PROFILES.get(m.profile, self.core.PROFILES['Mượt'])
                disp = m.display_settings(prof)
                machine_rows.append({
                    'index': m.index,
                    'name': m.name,
                    'model_id': m.model_id,
                    'model_label': m.model.label,
                    'category': m.category,
                    'is_tv': m.is_tv,
                    'resolution': f'{disp.width} × {disp.height}',
                    'profile': m.profile,
                    'graphics': m.graphics,
                    'storage_gb': m.storage_gb,
                    'audio': m.audio,
                    'root_mode': m.root_mode,
                    'proxy_mode': m.proxy_mode,
                    'proxy_address': m.proxy_address,
                    'running': m.running,
                    'booted': m.booted,
                    'busy': m.busy,
                    'status_title': m.status[0],
                    'status_detail': m.status[1],
                    'disk_used_label': used_label,
                    'compact_msg': self._compact_msg.get(m.index, ''),
                })
            return {
                'version': self.core.APP_VERSION,
                'sdk_path': str(self.sdk),
                'sdk_installed': self._is_sdk_installed(),
                'recommended_profile': self.core.recommended_profile(),
                'default_create_dir': str(self.core.default_new_avds_dir()),
                'next_index': self.next_index,
                'total_disk_label': f'{total_bytes / (1024 ** 3):.1f} GB' if any_disk_ready else 'Đang tính…',
                'machines': machine_rows,
                'notice': self.notice,
                'sdk_setup': {
                    'active': self.sdk_setup_active,
                    'title': self.sdk_setup_title,
                    'detail': self.sdk_setup_detail,
                    'percent': self.sdk_setup_percent,
                },
                'pending_update_prompt': self.pending_update_prompt,
            }

    def ack_update_prompt(self, version):
        with self.lock:
            self.update_prompted_version = version
            self.pending_update_prompt = None
        return {'ok': True}

    def start_machine(self, index, cold_boot=False):
        with self.lock:
            m = self._find_machine(int(index))
            if not m or m.busy or self.closing:
                return {'ok': False}
            if not m.installed:
                mode = m.image_mode
                threading.Thread(target=self._start_sdk_setup, args=(False, mode), daemon=True).start()
                return {'ok': False, 'needs_sdk': True}
            m.busy = True
            m.status = ('Đang khởi động lại…' if cold_boot else 'Đang khởi động…', 'Vui lòng chờ Android khởi tạo.')

        def worker():
            try:
                m.start(self.core.PROFILES[m.profile], m.renderer, m.audio, cold_boot=bool(cold_boot))
                m.status = ('Đang mở Android…', 'Cửa sổ máy ảo sẽ hiện trong giây lát.')
                self.analytics.track('machine_start', profile=m.profile, graphics=m.graphics, root=m.root_mode)
            except Exception as error:
                m.reap()
                m.status = ('Chưa khởi động được', str(error))
                self._set_notice(f'Lỗi khởi động {m.name}', str(error))
            finally:
                m.busy = False

        self.work.submit(worker)
        return {'ok': True}

    def stop_machine(self, index):
        with self.lock:
            m = self._find_machine(int(index))
            if not m or m.busy or not m.running:
                return {'ok': False}
            m.busy = True
            m.status = ('Đang dừng…', 'Đang lưu trạng thái máy ảo.')

        def worker():
            try:
                m.stop()
                m.reap()
                m.status = ('Đã dừng', 'Bấm ▶ để khởi động lại.')
            except Exception as error:
                m.status = ('Chưa dừng được', str(error))
                self._set_notice(f'Lỗi dừng {m.name}', str(error))
            finally:
                m.busy = False

        self.work.submit(worker)
        return {'ok': True}

    def update_machine(self, index, changes):
        with self.lock:
            m = self._find_machine(int(index))
            if not m or m.running or m.busy:
                return {'ok': False}
            if 'profile' in changes and changes['profile'] in self.core.PROFILES:
                m.profile = changes['profile']
            if 'graphics' in changes and changes['graphics'] in self.core.GRAPHICS:
                m.graphics = changes['graphics']
            if 'storage_gb' in changes:
                try:
                    val = int(changes['storage_gb'])
                    if val in self.core.STORAGE_OPTIONS:
                        m.storage_gb = val
                except (TypeError, ValueError):
                    pass
            if 'audio' in changes:
                m.audio = bool(changes['audio'])
            if 'root_mode' in changes and not m.is_tv:
                m.root_mode = bool(changes['root_mode'])
                if m.root_mode and not m.installed:
                    threading.Thread(target=self._start_sdk_setup, args=(False, 'root'), daemon=True).start()
            if 'proxy_mode' in changes and changes['proxy_mode'] in self.core.PROXY_MODE_LABELS:
                m.proxy_mode = changes['proxy_mode']
            if 'proxy_address' in changes:
                m.proxy_address = str(changes['proxy_address']).strip()
            self._save_machines()
        return {'ok': True}

    def rename_machine(self, index, new_name):
        with self.lock:
            m = self._find_machine(int(index))
            if not m or m.busy:
                return {'ok': False}
            cleaned = self.core.machine_name(new_name)
            if not cleaned:
                return {'ok': False}
            old_name = m.name
            m.name = cleaned
            self._save_machines()
            if m.running:
                win = m.window_handle()
                if win:
                    m.update_window_title(win)
            self._set_notice('Đã đổi tên', f'Đã đổi tên máy “{old_name}” thành “{cleaned}”.')
        return {'ok': True}

    def create_machine(self, payload):
        with self.lock:
            model_id = payload.get('model_id')
            if model_id not in self.core.DEVICE_MODELS:
                return {'ok': False, 'error': 'Dòng máy không hợp lệ.'}
            index = self.next_index
            name = self.core.machine_name(payload.get('name')) or f'Máy {index}'
            raw_home = payload.get('avd_home')
            if raw_home is None or (isinstance(raw_home, str) and not raw_home.strip()):
                raw_home = str(self.core.default_new_avds_dir())
            try:
                avd_home = self.core.storage_home(str(raw_home).strip())
                if not Path(avd_home.anchor).is_dir():
                    raise OSError(f'Không tìm thấy ổ đĩa hoặc thư mục gốc {avd_home.anchor}.')
                avd_home = avd_home.resolve()
                if any(p.suffix.lower() == '.avd' for p in (avd_home, *avd_home.parents)):
                    raise ValueError('Hãy chọn thư mục bên ngoài thư mục dữ liệu của các máy ảo (.avd).')
                avd_home.mkdir(parents=True, exist_ok=True)
                if avd_home == self.core.AVDS.resolve():
                    avd_home = self.core.AVDS
            except (OSError, ValueError) as error:
                return {'ok': False, 'error': str(error)}
            profile = payload.get('profile') if payload.get('profile') in self.core.PROFILES else self.core.recommended_profile()
            graphics = payload.get('graphics') if payload.get('graphics') in self.core.GRAPHICS else 'GPU của máy'
            try:
                storage_gb = int(payload.get('storage_gb', self.core.DEFAULT_STORAGE_GB))
            except (TypeError, ValueError):
                storage_gb = self.core.DEFAULT_STORAGE_GB
            if storage_gb not in self.core.STORAGE_OPTIONS:
                storage_gb = self.core.DEFAULT_STORAGE_GB
            model = self.core.DEVICE_MODELS[model_id]
            is_tv = model.category in ('android_tv', 'google_tv')
            root_mode = bool(payload.get('root_mode')) and not is_tv
            proxy_mode = payload.get('proxy_mode', 'none')
            if proxy_mode not in self.core.PROXY_MODE_LABELS:
                proxy_mode = 'none'
            settings = {
                'index': index,
                'name': name,
                'model': model_id,
                'report_model': True,
                'fingerprint_product': 'android_x86_64',
                'guest_serial': 'VD' + secrets.token_hex(8).upper(),
                'build_key': secrets.token_hex(8),
                'profile': profile,
                'graphics': graphics,
                'storage_gb': storage_gb,
                'audio': bool(payload.get('audio', True)),
                'root_mode': root_mode,
                'proxy_mode': proxy_mode,
                'proxy_address': str(payload.get('proxy_address', '')).strip(),
            }
            if avd_home != self.core.AVDS:
                settings['avd_home'] = str(avd_home)
            machine = self.core.Android(self.sdk, index, settings)
            try:
                with machine.reserve_storage():
                    self.machines.append(machine)
                    self.next_index = index + 1
                    self._save_machines()
            except Exception as error:
                if machine in self.machines:
                    self.machines.remove(machine)
                return {'ok': False, 'error': str(error)}

            if not machine.installed:
                threading.Thread(target=self._start_sdk_setup, args=(False, machine.image_mode), daemon=True).start()
            else:
                self._set_notice('Đã tạo máy mới', f'Đã tạo máy “{machine.name}” ({model.label} · {storage_gb} GB). Bấm ▶ để khởi động.')
            return {'ok': True, 'index': index}

    def delete_machine(self, index):
        with self.lock:
            m = self._find_machine(int(index))
            if not m or m.running or m.busy:
                return {'ok': False}
            self.machines.remove(m)
            pending = self.core.PendingDeletion(m.name, m.avd_home, m.build_key)
            self.deleting[m.index] = pending
            self._save_machines()

        def worker():
            try:
                self.core.purge_machine(m.index, pending)
                with self.lock:
                    self.deleting.pop(m.index, None)
                    self._save_machines()
                self._set_notice('Đã xóa máy', f'Đã xóa vĩnh viễn máy “{m.name}” và giải phóng ổ cứng.')
            except Exception as error:
                self._set_notice('Chưa xóa xong dữ liệu máy', str(error))

        self.work.submit(worker)
        return {'ok': True}

    def clone_machine(self, index, count=1):
        try:
            n_copies = int(count)
        except (TypeError, ValueError):
            return {'ok': False, 'error': 'Số lượng máy sao chép phải là số nguyên (1–20).'}
        if not 1 <= n_copies <= 20:
            return {'ok': False, 'error': 'Số lượng máy sao chép phải nằm trong khoảng 1–20.'}

        with self.lock:
            src = self._find_machine(int(index))
            if not src:
                return {'ok': False, 'error': 'Không tìm thấy máy nguồn.'}
            if src.running or src.busy:
                return {'ok': False, 'error': 'Hãy dừng máy nguồn trước khi sao chép.'}
            src_dir = src.device_dir
            if not src_dir.is_dir():
                return {'ok': False, 'error': f'Máy “{src.name}” chưa có dữ liệu đĩa ảo để sao chép (hãy khởi động ít nhất 1 lần trước).'}
            avd_home = src.avd_home
            src.busy = True

        skip_dirs = {'snapshots', 'tmpadbcmds'}
        skip_files = {
            'bootcompleted.ini', 'hardware-qemu.ini', 'netsim.ini', 'initrd',
            'read-snapshot.txt', 'snapshot.trace', 'version_num.cache',
            'nlndroid-sim.xml', 'vietdroid-sim.xml',
        }

        def should_skip_file(fname):
            low = fname.lower()
            if low in skip_files or low.endswith(('.lock', '.pid', '.tmp')):
                return True
            if low.startswith('profile-') and low.endswith('.ready'):
                return True
            return False

        def calc_copy_bytes(root):
            total = 0
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if d.lower() not in skip_dirs]
                for fn in filenames:
                    if should_skip_file(fn):
                        continue
                    with contextlib.suppress(OSError):
                        total += (Path(dirpath) / fn).stat().st_size
            return total

        def copy_avd_clean(s_dir, d_dir):
            d_dir.mkdir(parents=True, exist_ok=True)
            for dirpath, dirnames, filenames in os.walk(s_dir):
                dirnames[:] = [d for d in dirnames if d.lower() not in skip_dirs]
                rel = Path(dirpath).relative_to(s_dir)
                target_sub = d_dir / rel
                target_sub.mkdir(parents=True, exist_ok=True)
                for fn in filenames:
                    if should_skip_file(fn):
                        continue
                    src_file = Path(dirpath) / fn
                    dst_file = target_sub / fn
                    shutil.copy2(src_file, dst_file)

        try:
            per_copy_bytes = calc_copy_bytes(src_dir)
            needed_bytes = per_copy_bytes * n_copies + 256 * 1024 * 1024
            free_bytes = shutil.disk_usage(avd_home).free
            if free_bytes < needed_bytes:
                with self.lock:
                    src.busy = False
                need_gb = needed_bytes / (1024 ** 3)
                free_gb = free_bytes / (1024 ** 3)
                return {
                    'ok': False,
                    'error': f'Không đủ dung lượng ổ đĩa. Cần ~{need_gb:.1f} GB nhưng {avd_home.anchor} chỉ còn trống {free_gb:.1f} GB.',
                }
        except OSError as error:
            with self.lock:
                src.busy = False
            return {'ok': False, 'error': f'Không kiểm tra được dung lượng ổ đĩa: {error}'}

        self._set_notice(
            f'Đang sao chép {n_copies} máy…',
            f'Đang tạo {n_copies} bản sao từ “{src.name}” (~{(per_copy_bytes * n_copies) / (1024 ** 3):.1f} GB).',
        )

        def worker():
            created = 0
            try:
                for step in range(1, n_copies + 1):
                    self._set_notice(
                        f'Đang sao chép máy ({step}/{n_copies})…',
                        f'Đang sao chép dữ liệu từ “{src.name}” (giữ nguyên app & dữ liệu, tạo Serial/IMEI riêng)…',
                    )
                    with self.lock:
                        new_idx = self.next_index
                        used_names = {entry.name.casefold() for entry in self.machines}
                        existing_radios = [entry.radio for entry in self.machines if entry.radio is not None]
                        suffix = step
                        base_name = src.name
                        max_base = max(1, self.core.MAX_MACHINE_NAME - 8)
                        while True:
                            candidate = f'{base_name[:max_base]} ({suffix})'
                            if candidate.casefold() not in used_names:
                                new_name = candidate
                                break
                            suffix += 1

                        radio_dict = None
                        if src.radio is not None:
                            new_radio = self.core.RadioProfile.create(new_idx, existing_radios)
                            radio_dict = new_radio._asdict()

                        settings = {
                            'index': new_idx,
                            'name': new_name,
                            'model': src.model_id,
                            'report_model': src.report_model,
                            'profile': src.profile,
                            'graphics': src.graphics,
                            'audio': src.audio,
                            'storage_gb': src.storage_gb,
                            'guest_serial': 'VD' + secrets.token_hex(8).upper(),
                            'build_key': secrets.token_hex(8),
                        }
                        if src.fingerprint_product:
                            settings['fingerprint_product'] = src.fingerprint_product
                        if radio_dict is not None:
                            settings['radio'] = radio_dict
                        if avd_home != self.core.AVDS:
                            settings['avd_home'] = str(avd_home)
                        if src.root_mode:
                            settings['root_mode'] = True
                        if src.proxy_mode != 'none':
                            settings['proxy_mode'] = src.proxy_mode
                        if src.proxy_address:
                            settings['proxy_address'] = src.proxy_address

                        clone = self.core.Android(self.sdk, new_idx, settings)
                        self.next_index = new_idx + 1

                    reserved = False
                    try:
                        with clone.reserve_storage():
                            reserved = True
                            copy_avd_clean(src_dir, clone.device_dir)
                            prof = self.core.PROFILES.get(clone.profile, self.core.PROFILES['Mượt'])
                            clone.configure(prof, clone.renderer)
                            with self.lock:
                                self.machines.append(clone)
                                self._save_machines()
                            created += 1
                    except Exception:
                        if reserved:
                            with contextlib.suppress(Exception):
                                self.core.purge_machine(
                                    new_idx,
                                    self.core.PendingDeletion(clone.name, avd_home, clone.build_key),
                                )
                        raise

                self._set_notice(
                    'Đã sao chép xong',
                    f'Đã tạo {created} bản sao độc lập từ “{src.name}” (mỗi máy có Serial/IMEI/SIM và cổng riêng).',
                )
            except Exception as error:
                self._set_notice(
                    f'Sao chép dừng ở {created}/{n_copies}',
                    str(error),
                )
            finally:
                with self.lock:
                    src.busy = False

        self.work.submit(worker)
        return {'ok': True}

    def compact_machine(self, index):
        with self.lock:
            m = self._find_machine(int(index))
            if not m or m.busy:
                return {'ok': False, 'message': 'Máy đang bận xử lý tác vụ khác.'}
            m.busy = True
            m.status = ('Đang thu gọn dung lượng…', 'Giữ nguyên toàn bộ ứng dụng, tài khoản & thông số máy.')
            self._compact_msg[m.index] = 'Đang nén đĩa ảo (giữ nguyên dữ liệu)…'

        def worker():
            try:
                ok, msg = m.compact_disk()
                used = m.disk_usage_bytes()
                with self.lock:
                    self._disk_cache[m.index] = (time.monotonic(), used)
                    self._compact_msg[m.index] = msg
                m.status = ('Đã thu gọn dung lượng' if ok else 'Thu gọn thất bại', msg)
                if not ok:
                    self._set_notice(f'Thu gọn {m.name}', msg)
            except Exception as error:
                with self.lock:
                    self._compact_msg[m.index] = f'Lỗi: {error}'
                m.status = ('Thu gọn thất bại', str(error))
            finally:
                m.busy = False

        self.work.submit(worker)
        return {'ok': True, 'message': 'Đang thu gọn đĩa ảo…'}

    def open_store(self, index):
        m = self._find_machine(int(index))
        if not m or not m.running:
            return {'ok': False}
        self.work.submit(m.open_store)
        return {'ok': True}

    def install_apk(self, index):
        m = self._find_machine(int(index))
        if not m or not m.running or not self._window:
            return {'ok': False}
        files = self._window.create_file_dialog(
            webview.OPEN_DIALOG,
            file_types=('Ứng dụng Android (*.apk)', 'Tất cả tệp (*.*)'),
        )
        if not files:
            return {'ok': False}
        apk_path = Path(files[0])

        def worker():
            m.busy = True
            m.status = ('Đang cài APK…', apk_path.name)
            try:
                m.install_apk(apk_path)
                m.status = ('Đã cài xong APK', apk_path.name)
                self._set_notice('Cài APK thành công', f'Đã cài {apk_path.name} vào máy “{m.name}”.')
            except Exception as error:
                m.status = ('Cài APK lỗi', str(error))
                self._set_notice('Cài APK thất bại', str(error))
            finally:
                m.busy = False

        self.work.submit(worker)
        return {'ok': True}

    def create_shortcut(self, index):
        m = self._find_machine(int(index))
        if not m:
            return {'ok': False}
        try:
            self.core.update_machine_shortcuts(m.index, m.name, create=True)
            self._set_notice('Đã tạo lối tắt', f'Đã thêm lối tắt “NLNDroid - {m.name}” ra Desktop.')
            return {'ok': True}
        except Exception as error:
            self._set_notice('Chưa tạo được lối tắt', str(error))
            return {'ok': False}

    def test_proxy(self, index):
        m = self._find_machine(int(index))
        if not m:
            return {'ok': False, 'message': 'Không tìm thấy máy.'}
        if m.proxy_mode == 'none':
            return {'ok': False, 'message': 'Hãy chọn HTTP hoặc SOCKS5 trước.'}
        try:
            spec = self.core.parse_proxy(m.proxy_address, default_scheme=m.proxy_mode)
            if spec is None:
                return {'ok': False, 'message': 'Nhập host:port[:user:pass]'}
            info = self.core.test_proxy(spec, 8)
            country = f' ({info["country"]})' if info.get('country') else ''
            return {'ok': True, 'message': f'● OK · {info["ip"]}{country} · {info["latency_ms"]} ms'}
        except Exception as error:
            return {'ok': False, 'message': f'Lỗi: {error}'}

    def pick_sdk(self):
        if not self._window:
            return {'ok': False}
        folders = self._window.create_file_dialog(webview.FOLDER_DIALOG, directory=str(self.sdk))
        if not folders:
            return {'ok': False}
        chosen = Path(folders[0])
        with self.lock:
            self.sdk = chosen
            self.core.write_text(self.core.SDK_PATH, str(chosen))
            for m in self.machines:
                m.set_sdk(chosen)
            self._set_notice('Đã đổi thư mục SDK', str(chosen))
        return {'ok': True}

    def pick_create_location(self):
        if not self._window:
            return ''
        folders = self._window.create_file_dialog(
            webview.FOLDER_DIALOG,
            directory=str(self.core.default_new_avds_dir()),
        )
        return str(folders[0]) if folders else ''

    def open_log(self, index):
        m = self._find_machine(int(index)) if index else (self.machines[0] if self.machines else None)
        if not m:
            return {'ok': False}
        if not m.log.is_file():
            self._set_notice('Chưa có nhật ký', f'Máy “{m.name}” chưa có tệp nhật ký (hãy thử khởi động trước).')
            return {'ok': False}
        self._open_file(m.log)
        return {'ok': True}

    def open_guide(self):
        readme = self.core.APP_DIR / 'README.md'
        if readme.is_file():
            self._open_file(readme)
        return {'ok': True}

    def open_website(self):
        return {'ok': False, 'error': 'Đã chặn mở liên kết ngoài vì lý do bảo mật.'}

    def _open_file(self, path):
        if self.core.IS_WINDOWS:
            with contextlib.suppress(OSError):
                os.startfile(str(path))
        elif self.core.IS_MACOS:
            with contextlib.suppress(OSError):
                subprocess.Popen(['open', str(path)])
        else:
            with contextlib.suppress(OSError):
                subprocess.Popen(['xdg-open', str(path)])

    def cancel_sdk_setup(self):
        self.sdk_setup_cancel.set()
        return {'ok': True}

    def _start_sdk_setup(self, automatic=False, mode='playstore'):
        with self.lock:
            if self.sdk_setup_active or self.closing:
                return
            self.sdk_setup_active = True
            self.sdk_setup_cancel.clear()
            labels = {
                'playstore': 'Đang tải Android 14 (CH Play chính chủ)…',
                'root': 'Đang tải ảnh Android 14 Root (Google APIs)…',
                'android_tv': 'Đang tải ảnh Android TV 14 chính chủ…',
                'google_tv': 'Đang tải ảnh Google TV 14 chính chủ…',
            }
            self.sdk_setup_title = labels.get(mode, 'Đang tải thành phần Android 14…')
            self.sdk_setup_detail = 'Đang kết nối máy chủ Google…'
            self.sdk_setup_percent = 1.0

        def on_progress(title, detail, fraction):
            with self.lock:
                self.sdk_setup_title = str(title)
                self.sdk_setup_detail = str(detail)
                self.sdk_setup_percent = max(0.0, min(100.0, float(fraction) * 100.0))

        try:
            import android_setup
            chosen_sdk = android_setup.install_android_sdk(
                self.sdk,
                cancel_event=self.sdk_setup_cancel,
                progress_callback=on_progress,
                root_mode=(mode == 'root'),
                image_mode=mode,
            )
            if chosen_sdk and chosen_sdk != self.sdk:
                with self.lock:
                    self.sdk = chosen_sdk
                    self.core.write_text(self.core.SDK_PATH, str(chosen_sdk))
                    for m in self.machines:
                        m.set_sdk(chosen_sdk)
            self._set_notice('Tải hoàn tất', 'Đã cài đặt xong thành phần Android 14. Bấm ▶ trên máy ảo để khởi động!')
        except Exception as error:
            if self.sdk_setup_cancel.is_set():
                self._set_notice('Đã hủy tải', 'Bạn có thể bấm ▶ để tiếp tục tải lại bất cứ lúc nào.')
            else:
                self._set_notice('Lỗi tải Android 14', str(error))
        finally:
            with self.lock:
                self.sdk_setup_active = False

    def check_updates_manual(self):
        self._set_notice('Đang kiểm tra cập nhật…', 'Đang kết nối GitHub Releases…')
        threading.Thread(target=self._check_updates, args=(False,), daemon=True).start()
        return {'ok': True}

    def _check_updates(self, silent=True):
        try:
            import updater
            release = updater.check_for_update(
                self.core.APP_VERSION,
                raise_if_unconfigured=not silent,
            )
        except Exception as error:
            if not silent:
                self._set_notice('Chưa kiểm tra được cập nhật', str(error))
            return
        if release is None:
            if not silent:
                self._set_notice('Đã là bản mới nhất', f'NLNDroid v{self.core.APP_VERSION} là phiên bản mới nhất trên GitHub.')
            return
        with self.lock:
            self.update_release = release
            if self.update_prompted_version != release.version or not silent:
                self.pending_update_prompt = {
                    'version': release.version,
                    'notes': release.notes,
                }
            self._set_notice(
                f'Có phiên bản mới v{release.version}',
                release.notes or 'Bấm Cập nhật ngay để tải và nâng cấp từ GitHub Releases.',
                action_label='Cập nhật ngay',
                action_id='install_update',
            )

    def install_update(self):
        with self.lock:
            rel = self.update_release
            if not rel or self.sdk_setup_active:
                return {'ok': False}
            self.sdk_setup_active = True
            self.sdk_setup_cancel.clear()
            self.sdk_setup_title = f'Đang tải NLNDroid v{rel.version}…'
            self.sdk_setup_detail = 'Đang tải từ GitHub Releases và xác thực SHA-256…'
            self.sdk_setup_percent = 5.0

        def worker():
            try:
                import updater

                def on_prog(title, detail, fraction):
                    with self.lock:
                        self.sdk_setup_title = str(title)
                        self.sdk_setup_detail = str(detail)
                        self.sdk_setup_percent = max(0.0, min(100.0, float(fraction) * 100.0))

                installer = updater.download_update(
                    rel,
                    self.core.DATA / 'updates',
                    self.sdk_setup_cancel,
                    on_prog,
                )
                self.update_installer = installer
                self._set_notice('Đang mở bộ cài bản mới…', 'NLNDroid sẽ đóng lại và khởi chạy trình cài đặt đã xác thực SHA-256.')
                time.sleep(0.5)
                if self._window:
                    self._window.destroy()
            except Exception as error:
                self._set_notice('Lỗi cập nhật', str(error))
            finally:
                with self.lock:
                    self.sdk_setup_active = False

        threading.Thread(target=worker, daemon=True).start()
        return {'ok': True}

    def _poll_loop(self):
        while not self.stop_poll.wait(1.5):
            if self.closing:
                break
            try:
                queued = self.core.take_launch()
                if queued is not None:
                    self.start_machine(queued, False)
                for m in list(self.machines):
                    self._poll_one(m)
            except Exception:
                pass

    def _poll_one(self, machine):
        if machine.busy or machine.process is None:
            return
        if not machine.running:
            failed = machine.process.returncode != 0 or machine.qemu_abort_logged()
            machine.reap()
            machine.status = (
                ('Android thoát do lỗi', 'Xem Nhật ký hoặc bấm ▶ để mở lại.')
                if failed
                else ('Đã dừng', 'Bấm ▶ để khởi động lại.')
            )
            return
        if not machine.abort_cleanup_attempted and machine.qemu_abort_logged():
            machine.abort_cleanup_attempted = True
            self.work.submit(machine.close_aborted_qemu)
            return
        window = machine.window_handle()
        if window:
            machine.update_window_title(window)
            if not machine.window_centered:
                area = _current_work_area(self.core)
                if area is not None:
                    machine.center_window(window, area)
        if not machine.booted and machine.probe is None:
            machine.probe = self.work.submit(machine.ready)
        elif machine.probe is not None and machine.probe.done():
            try:
                readiness = machine.probe.result()
            except OSError:
                readiness = 'starting'
            machine.probe = None
            if readiness == 'ready':
                machine.booted = True
                if machine.root_mode:
                    machine.status = ('Android Root sẵn sàng', 'Đã bật quyền Root (adb root & su).')
                else:
                    machine.status = ('Android sẵn sàng', 'Mở CH Play hoặc cài APK trực tiếp.')
            elif readiness == 'waiting':
                machine.status = ('Android đang chậm phản hồi', 'Bấm Wait trong cửa sổ Android để tiếp tục.')
            elif time.monotonic() - machine.started > 120:
                machine.status = ('Đang chờ Android', 'Thử đổi Đồ họa sang OpenGL/CPU hoặc chọn Siêu nhẹ.')

    def shutdown(self):
        self.closing = True
        self.stop_poll.set()
        self._batch_cancel.set()
        with contextlib.suppress(Exception):
            self._macro_recorder.stop()
            self._macro_runner.stop_all()
            self._sync_ctrl.stop()
        for m in list(self.machines):
            if m.running:
                with contextlib.suppress(Exception):
                    m.stop()
                    m.reap()
        self.work.shutdown(wait=False)
        installer = self.update_installer
        if installer is not None and installer.is_file():
            if self.core.IS_WINDOWS:
                with contextlib.suppress(OSError):
                    # Wait ~2s after exit so PyInstaller --onefile releases its lock on NLNDroid.exe.
                    inst_str = str(installer)
                    cmd_str = f'ping -n 3 127.0.0.1 >nul & start "" "{inst_str}" /SILENT /CLOSEAPPLICATIONS /LAUNCHAFTERUPDATE'
                    subprocess.Popen(
                        ['cmd.exe', '/c', cmd_str],
                        cwd=str(installer.parent),
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=0x08000000 | 0x00000008,  # CREATE_NO_WINDOW | DETACHED_PROCESS
                    )
            elif self.core.IS_MACOS:
                with contextlib.suppress(OSError):
                    subprocess.Popen(['open', str(installer)])
            elif self.core.IS_LINUX:
                with contextlib.suppress(OSError):
                    subprocess.Popen(['xdg-open', str(installer.parent)])

    # ---- Batch Start / Stop / Window Tiling / Macro / Multi-Sync API ----
    def _machine_resolution(self, m):
        prof = self.core.PROFILES.get(m.profile, self.core.PROFILES['Mượt'])
        disp = m.display_settings(prof)
        return macro_engine.get_screen_size(m, disp.width, disp.height)

    def get_ops_state(self):
        with self.lock:
            running_count = sum(1 for m in self.machines if m.running)
        return {
            'ram_total_mb': self.core.host_memory_mb(),
            'ram_free_mb': self.core.host_free_memory_mb(),
            'running_count': running_count,
            'macros': self._macro_store.list_macros(),
            'recorder': self._macro_recorder.status(),
            'runners': self._macro_runner.status_map(),
            'sync': self._sync_ctrl.status(),
        }

    def batch_start_machines(self, indices, delay_sec=4):
        try:
            delay = max(1.0, min(30.0, float(delay_sec)))
        except (TypeError, ValueError):
            delay = 4.0
        target_ids = [int(i) for i in (indices or [])]
        if not target_ids:
            return {'ok': False, 'message': 'Hãy chọn ít nhất 1 máy ảo.'}
        self._batch_cancel.clear()

        def worker():
            for pos, mid in enumerate(target_ids):
                if self.closing or self._batch_cancel.is_set():
                    break
                with self.lock:
                    m = self._find_machine(mid)
                    if not m or m.running or m.busy:
                        continue
                self.start_machine(mid, cold_boot=False)
                if pos < len(target_ids) - 1:
                    self._batch_cancel.wait(delay)

        threading.Thread(target=worker, daemon=True).start()
        return {'ok': True, 'message': f'Đang mở so le {len(target_ids)} tab ({delay:.0f}s/tab)…'}

    def batch_stop_machines(self, indices):
        self._batch_cancel.set()
        target_ids = [int(i) for i in (indices or [])]
        stopped = 0
        for mid in target_ids:
            self._macro_runner.stop(mid)
            with self.lock:
                m = self._find_machine(mid)
            if m and m.running:
                self.stop_machine(mid)
                stopped += 1
        return {'ok': True, 'message': f'Đang dừng {stopped} tab.'}

    def tile_windows(self, cols=0, size_scale=0.88):
        with self.lock:
            machines = list(self.machines)
        count = self.core.tile_machine_windows(machines, int(cols or 0), float(size_scale or 0.88))
        return {'ok': count > 0, 'message': f'Đã xếp lưới {count} cửa sổ.' if count else 'Không có cửa sổ máy ảo nào đang mở.'}

    def windows_visibility(self, minimize=False):
        with self.lock:
            machines = list(self.machines)
        count = self.core.set_machine_windows_visibility(machines, bool(minimize))
        verb = 'thu nhỏ' if minimize else 'hiện'
        return {'ok': count > 0, 'message': f'Đã {verb} {count} cửa sổ.' if count else 'Chưa có máy ảo nào đang chạy.'}

    def save_macro(self, name, steps):
        try:
            self._macro_store.upsert_macro({'name': name, 'steps': steps})
            return {'ok': True, 'macros': self._macro_store.list_macros()}
        except Exception as error:
            return {'ok': False, 'error': str(error)}

    def delete_macro(self, name):
        self._macro_store.delete_macro(name)
        return {'ok': True, 'macros': self._macro_store.list_macros()}

    def start_macro_record(self, machine_index):
        with self.lock:
            m = self._find_machine(int(machine_index or 0))
        if not m or not m.running:
            return {'ok': False, 'error': 'Hãy chọn 1 máy ảo đang chạy để ghi.'}
        w, h = self._machine_resolution(m)
        try:
            self._macro_recorder.start(m, w, h)
            return {'ok': True}
        except Exception as error:
            return {'ok': False, 'error': str(error)}

    def stop_macro_record(self):
        steps = self._macro_recorder.stop()
        return {'ok': True, 'steps': steps}

    def start_macro_play(self, name, steps, target_indices, loops=0, delay_jitter_ms=0, coord_jitter_px=0):
        clean = macro_engine.sanitize_macro({'name': name or 'Macro tạm', 'steps': steps})
        if not clean or not clean['steps']:
            return {'ok': False, 'error': 'Macro chưa có bước thao tác nào.'}
        ids = [int(i) for i in (target_indices or [])]
        if not ids:
            return {'ok': False, 'error': 'Hãy tích chọn ít nhất 1 tab để chạy macro.'}
        started = 0
        for mid in ids:
            with self.lock:
                m = self._find_machine(mid)
            if m and m.running:
                self._macro_runner.start(m, clean, loops=loops, delay_jitter_ms=delay_jitter_ms, coord_jitter_px=coord_jitter_px)
                started += 1
        if started == 0:
            return {'ok': False, 'error': 'Không có tab nào đã chọn đang chạy.'}
        return {'ok': True, 'started': started}

    def stop_all_macros(self):
        self._macro_runner.stop_all()
        return {'ok': True}

    def start_sync(self, master_index, slave_indices, delay_jitter_ms=0, coord_jitter_px=0):
        with self.lock:
            master = self._find_machine(int(master_index or 0))
            slaves_with_res = []
            for sid in (slave_indices or []):
                sm = self._find_machine(int(sid))
                if sm and sm.running and (not master or sm.index != master.index):
                    w, h = self._machine_resolution(sm)
                    slaves_with_res.append((sm, w, h))
        try:
            self._sync_ctrl.start(master, slaves_with_res, delay_jitter_ms=delay_jitter_ms, coord_jitter_px=coord_jitter_px)
            return {'ok': True}
        except Exception as error:
            return {'ok': False, 'error': str(error)}

    def stop_sync(self):
        self._sync_ctrl.stop()
        return {'ok': True}

    def sync_send_key(self, keycode):
        self._sync_ctrl.send_key_all(int(keycode))
        return {'ok': True}

    def sync_send_text(self, text):
        self._sync_ctrl.send_text_all(str(text))
        return {'ok': True}


def _current_work_area(core):
    if core.IS_WINDOWS:
        try:
            hwnd = core.USER32.FindWindowW(None, 'NLNDroid')
            mon = core.display_monitor(hwnd) if hwnd else core.display_monitor(None)
            if mon:
                info = core.MonitorInfo(ctypes.sizeof(core.MonitorInfo))
                if core.USER32.GetMonitorInfoW(mon, ctypes.byref(info)):
                    return info.work
            rect = core.wintypes.RECT()
            if core.USER32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):  # SPI_GETWORKAREA
                return rect
        except Exception:
            pass
    try:
        screens = webview.screens
        if screens:
            s = screens[0]
            return core.SimpleRect(0, 0, int(s.width), int(s.height))
    except Exception:
        pass
    return None


def _brand_logo_html(core):
    for name in ('NLNDroid.png', 'NLNDroid-glow.png'):
        p = core.APP_DIR / name
        if p.is_file():
            try:
                b64 = base64.b64encode(p.read_bytes()).decode('ascii')
                return f'<img src="data:image/png;base64,{b64}" alt="NLNDroid">'
            except OSError:
                pass
    return (
        '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="white" '
        'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">'
        '<rect x="6" y="2.5" width="12" height="19" rx="3"/><path d="m9.5 9.5 2.5 5 2.5-5"/></svg>'
    )


def run_liquid_glass_app(core, requested=None, auto_setup=False):
    bridge = LiquidGlassBridge(core, requested_machine=requested, auto_setup=auto_setup)
    html = (
        HTML_TEMPLATE
        .replace('__BRAND_LOGO_HTML__', _brand_logo_html(core))
        .replace('__APP_VERSION__', core.APP_VERSION)
    )
    width, height = 1180, 760
    x, y = None, None
    area = _current_work_area(core)
    if area is not None:
        scale = 1.0
        if core.IS_WINDOWS:
            with contextlib.suppress(Exception):
                mon = core.display_monitor(None)
                if mon:
                    scale = max(1.0, core.monitor_dpi(mon) / 96.0)
        logical_area = core.SimpleRect(
            int(round(area.left / scale)),
            int(round(area.top / scale)),
            int(round(area.right / scale)),
            int(round(area.bottom / scale)),
        )
        avail_w = max(920, int(logical_area.right - logical_area.left) - 40)
        avail_h = max(600, int(logical_area.bottom - logical_area.top) - 40)
        width = min(width, avail_w)
        height = min(height, avail_h)
        x, y = core.centered_position(logical_area, width, height)
    window = webview.create_window(
        'NLNDroid',
        html=html,
        js_api=bridge,
        width=width,
        height=height,
        x=x,
        y=y,
        min_size=(920, 600),
        resizable=True,
        background_color='#070b14',
    )
    bridge.attach_window(window)
    storage_dir = core.DATA / 'webview2'
    with contextlib.suppress(OSError):
        storage_dir.mkdir(parents=True, exist_ok=True)
    try:
        webview.start(
            bridge.start_background_services,
            gui='edgechromium' if core.IS_WINDOWS else None,
            storage_path=str(storage_dir),
            debug=False,
        )
    finally:
        bridge.shutdown()
