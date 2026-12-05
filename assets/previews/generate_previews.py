#!/usr/bin/env python3
"""Reproducible Apple-grade studio visual preview board generator for BentoKit v4.

Generates 6 high-resolution, labeled specimen posters in assets/previews/ using
BentoKit's real compiled Swift & Python tools:
  - apple-bento/bin/compose
  - apple-bento/bin/backdrop
  - apple-bento/bin/glassword (via tools/hero.sh)
  - apple-bento/bin/glyph
  - apple-bento/bin/keycaps
  - apple-bento/bin/tilt3d
  - apple-bento/tools/bezel.py (composite & composite-duo)
  - apple-bento/tools/kinds.py (build_tile)
  - apple-bento/tools/ingest_brand.py
  - apple-bento/tools/curate_style.py
  - apple-bento/tools/hero.sh (+ tools/glass_proof.py)

Usage:
  python3 assets/previews/generate_previews.py [--only 1,2,3,4,5,6] [--keep-tmp]
"""
import argparse
import concurrent.futures
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from PIL import Image

PREVIEWS_DIR = Path(__file__).resolve().parent
REPO_ROOT = PREVIEWS_DIR.parent.parent
AB_ROOT = REPO_ROOT / "apple-bento"
BIN_DIR = AB_ROOT / "bin"
TOOLS_DIR = AB_ROOT / "tools"
WORK_DIR = None

X_ASSETS = REPO_ROOT / "examples" / "x" / "assets"
REDDIT_ASSETS = REPO_ROOT / "examples" / "reddit" / "assets"
CAROUSEL_ASSETS = REPO_ROOT / "examples" / "carousel" / "assets"
BENTOKIT_ICON = REPO_ROOT / "assets" / "bentokit-icon.png"

sys.path.insert(0, str(TOOLS_DIR))
import kinds as bento_kinds  # noqa: E402

FIELD_HEX = "#E9E9E9"
INK_DARK = "#1D1D1F"
INK_MUTED = "#6E6E73"
INK_LIGHT = "#FFFFFF"
INK_LIGHT_MUTED = "#A1A1AA"


# ---------------------------------------------------------------------------
# Embedded Native 3x SwiftUI Screen Renderer (zero fake placeholders)
# ---------------------------------------------------------------------------
SWIFT_SCREEN_RENDERER = r'''
import AppKit
import CoreGraphics
import Foundation
import SwiftUI

extension Color {
    init(hex: String) {
        var s = hex.trimmingCharacters(in: .whitespacesAndNewlines)
        if s.hasPrefix("#") { s.removeFirst() }
        var v: UInt64 = 0
        Scanner(string: s).scanHexInt64(&v)
        let r = Double((v >> 16) & 0xFF) / 255.0
        let g = Double((v >> 8) & 0xFF) / 255.0
        let b = Double(v & 0xFF) / 255.0
        self.init(.sRGB, red: r, green: g, blue: b, opacity: 1.0)
    }
}

struct ThemeSpec {
    let id: String
    let appName: String
    let headline: String
    let subtitle: String
    let accent: Color
    let accent2: Color
    let bg: Color
    let surface: Color
    let surface2: Color
    let ink: Color
    let muted: Color
    let dark: Bool
    let icon: String
    let sidebarItems: [(String, String)]
    let metrics: [(String, String, String)]
    let style: String // analytics, audio, studio, photo, editorial, code, calculator
}

func makeThemes() -> [String: ThemeSpec] {
    let list: [ThemeSpec] = [
        ThemeSpec(
            id: "silver", appName: "Lumina", headline: "Ocean Gradient System", subtitle: "Canvas 3840 x 2160  |  Display P3",
            accent: Color(hex: "#2563EB"), accent2: Color(hex: "#06B6D4"),
            bg: Color(hex: "#F5F6FA"), surface: Color(hex: "#FFFFFF"), surface2: Color(hex: "#ECEFF6"),
            ink: Color(hex: "#1D1D1F"), muted: Color(hex: "#6E6E73"), dark: false, icon: "sun.max.fill",
            sidebarItems: [("Canvas", "square.grid.2x2"), ("Layers", "square.3.layers.3d"), ("Tokens", "paintpalette"), ("Export", "square.and.arrow.up")],
            metrics: [("Contrast", "16.8:1", "AAA"), ("Frame Time", "4.2 ms", "120 Hz"), ("Gamut", "100%", "Display P3")],
            style: "studio"
        ),
        ThemeSpec(
            id: "blue", appName: "Clear Sky", headline: "Global Revenue Pulse", subtitle: "Realtime Telemetry  |  Q4 Release",
            accent: Color(hex: "#1219ED"), accent2: Color(hex: "#3B82F6"),
            bg: Color(hex: "#F4F6FF"), surface: Color(hex: "#FFFFFF"), surface2: Color(hex: "#E6EAFF"),
            ink: Color(hex: "#111322"), muted: Color(hex: "#5B607A"), dark: false, icon: "chart.line.uptrend.xyaxis",
            sidebarItems: [("Overview", "gauge.with.dots.needle.67percent"), ("MRR Growth", "chart.bar.fill"), ("Customers", "person.2.fill"), ("Releases", "shippingbox.fill")],
            metrics: [("Active Seats", "48.2K", "+18.4%"), ("Retention", "96.4%", "30-day"), ("Latency", "24 ms", "Global Edge")],
            style: "analytics"
        ),
        ThemeSpec(
            id: "green", appName: "Kora Studio", headline: "Spatial Atmos Master", subtitle: "124.0 BPM  |  32-bit Float  |  96 kHz",
            accent: Color(hex: "#10B981"), accent2: Color(hex: "#F59E0B"),
            bg: Color(hex: "#0B110F"), surface: Color(hex: "#131C19"), surface2: Color(hex: "#1A2723"),
            ink: Color(hex: "#F4FAF7"), muted: Color(hex: "#8AA89D"), dark: true, icon: "waveform",
            sidebarItems: [("Analog Pad", "waveform.path"), ("Sub Bass", "dial.low.fill"), ("Amber Pluck", "music.note"), ("Spatial Bus", "dot.radiowaves.left.and.right")],
            metrics: [("Loudness", "-14.0", "LUFS"), ("Phase", "+0.98", "Coherent"), ("CPU Load", "12%", "M4 Neural")],
            style: "audio"
        ),
        ThemeSpec(
            id: "yellow", appName: "Solstice", headline: "Autumn Design Issue", subtitle: "Editorial Grid  |  Typeface Specimen",
            accent: Color(hex: "#D97706"), accent2: Color(hex: "#F59E0B"),
            bg: Color(hex: "#FFFDF5"), surface: Color(hex: "#FFFFFF"), surface2: Color(hex: "#FEF3C7"),
            ink: Color(hex: "#1F1A12"), muted: Color(hex: "#786C58"), dark: false, icon: "book.pages.fill",
            sidebarItems: [("Cover Story", "doc.richtext"), ("Typography", "textformat"), ("Plates", "photo.on.rectangle"), ("Print Proof", "printer.fill")],
            metrics: [("Baseline", "8 pt", "Optical"), ("Margins", "48 px", "Balanced"), ("Chapters", "14", "Ready")],
            style: "editorial"
        ),
        ThemeSpec(
            id: "orange", appName: "Ember Lab", headline: "Sunset RAW Grade", subtitle: "ProRAW 48 MP  |  ACEScg Pipeline",
            accent: Color(hex: "#F97316"), accent2: Color(hex: "#FBBF24"),
            bg: Color(hex: "#14110E"), surface: Color(hex: "#1E1915"), surface2: Color(hex: "#2B241E"),
            ink: Color(hex: "#FFF8F1"), muted: Color(hex: "#A8998B"), dark: true, icon: "camera.aperture",
            sidebarItems: [("Exposure", "sun.max"), ("Color Curves", "slider.horizontal.3"), ("Film Grain", "circle.dotted"), ("Export LUT", "cube.fill")],
            metrics: [("Temp", "5600K", "+4 Tint"), ("Dynamic", "14.2 EV", "HDR10"), ("Shadows", "+18%", "Clean")],
            style: "photo"
        ),
        ThemeSpec(
            id: "pink", appName: "Petal UI", headline: "Spring Component Kit", subtitle: "Design Tokens  |  Liquid Glass v4",
            accent: Color(hex: "#E11D48"), accent2: Color(hex: "#FB7185"),
            bg: Color(hex: "#FFF5F7"), surface: Color(hex: "#FFFFFF"), surface2: Color(hex: "#FFE4EA"),
            ink: Color(hex: "#241318"), muted: Color(hex: "#845A66"), dark: false, icon: "swatchpalette.fill",
            sidebarItems: [("Buttons", "capsule.fill"), ("Surfaces", "rectangle.stack.fill"), ("Motion", "slider.horizontal.3"), ("Icons", "app.fill")],
            metrics: [("Components", "142", "Verified"), ("Tokens", "88", "OKLCH"), ("Coverage", "100%", "Light+Dark")],
            style: "studio"
        ),
        ThemeSpec(
            id: "purple", appName: "Nebula", headline: "Midnight Synth Sessions", subtitle: "Lossless Spatial Audio  |  Curated",
            accent: Color(hex: "#8B5CF6"), accent2: Color(hex: "#EC4899"),
            bg: Color(hex: "#110E1B"), surface: Color(hex: "#1B162B"), surface2: Color(hex: "#27203D"),
            ink: Color(hex: "#F7F5FF"), muted: Color(hex: "#A499C4"), dark: true, icon: "music.note.list",
            sidebarItems: [("Listen Now", "play.circle.fill"), ("Spatial Mix", "hifispeaker.2.fill"), ("Stems", "slider.vertical.3"), ("Library", "square.stack.fill")],
            metrics: [("Bitrate", "24-bit", "192 kHz"), ("Rooms", "7.1.4", "Atmos"), ("Tracks", "2,480", "Lossless")],
            style: "audio"
        ),
        ThemeSpec(
            id: "midnight", appName: "Obsidian Code", headline: "SwiftShader.swift", subtitle: "Metal 4 Pipeline  |  Zero Warnings",
            accent: Color(hex: "#38BDF8"), accent2: Color(hex: "#818CF8"),
            bg: Color(hex: "#0A0D14"), surface: Color(hex: "#121722"), surface2: Color(hex: "#1B2333"),
            ink: Color(hex: "#F1F5F9"), muted: Color(hex: "#8696B0"), dark: true, icon: "chevron.left.forwardslash.chevron.right",
            sidebarItems: [("Renderer", "cpu"), ("Shaders", "cube.transparent.fill"), ("Previews", "macwindow"), ("Benchmarks", "speedometer")],
            metrics: [("Build", "0.84s", "Incremental"), ("FPS", "120", "Locked"), ("Memory", "42 MB", "Zero Leak")],
            style: "code"
        ),
        ThemeSpec(
            id: "starlight", appName: "Calculator", headline: "Scientific & Math Notes", subtitle: "macOS Studio  |  Live Variables",
            accent: Color(hex: "#E79016"), accent2: Color(hex: "#D06349"),
            bg: Color(hex: "#FAF7F2"), surface: Color(hex: "#FFFFFF"), surface2: Color(hex: "#F2ECE1"),
            ink: Color(hex: "#1D1B18"), muted: Color(hex: "#787166"), dark: false, icon: "plus.forwardslash.minus",
            sidebarItems: [("Basic", "number"), ("Scientific", "function"), ("Math Notes", "pencil.and.outline"), ("Convert", "arrow.left.arrow.right")],
            metrics: [("Precision", "64-bit", "Exact"), ("Variables", "12", "Linked"), ("Graph", "60 fps", "Interactive")],
            style: "calculator"
        ),
        ThemeSpec(
            id: "sky", appName: "Aether Weather", headline: "Cupertino  |  22 deg", subtitle: "Clear Sky  |  UV 4  |  Air Quality 18",
            accent: Color(hex: "#0284C7"), accent2: Color(hex: "#38BDF8"),
            bg: Color(hex: "#F0F8FF"), surface: Color(hex: "#FFFFFF"), surface2: Color(hex: "#DFF0FF"),
            ink: Color(hex: "#0F1E2E"), muted: Color(hex: "#52708B"), dark: false, icon: "cloud.sun.fill",
            sidebarItems: [("Forecast", "sun.max.fill"), ("Radar", "map.fill"), ("Wind", "wind"), ("Air Quality", "aqi.low")],
            metrics: [("Humidity", "42%", "Ideal"), ("Wind", "11 km/h", "WNW"), ("Visibility", "24 km", "Crystal")],
            style: "analytics"
        ),
        ThemeSpec(
            id: "citrus", appName: "Zest Finance", headline: "Treasury & Cashflow", subtitle: "Multi-Currency  |  Live Ledger",
            accent: Color(hex: "#65A30D"), accent2: Color(hex: "#EAB308"),
            bg: Color(hex: "#F9FBF2"), surface: Color(hex: "#FFFFFF"), surface2: Color(hex: "#ECF4D3"),
            ink: Color(hex: "#18210E"), muted: Color(hex: "#637250"), dark: false, icon: "leaf.fill",
            sidebarItems: [("Balances", "creditcard.fill"), ("Forecast", "chart.xyaxis.line"), ("Invoices", "doc.text.fill"), ("Insights", "chart.bar.fill")],
            metrics: [("Runway", "28 mo", "Healthy"), ("Net Yield", "+6.4%", "APY"), ("Burn", "-14%", "Optimized")],
            style: "analytics"
        ),
        ThemeSpec(
            id: "indigo", appName: "Indigo Mail", headline: "Priority Inbox", subtitle: "4 Unread  |  Smart Summaries",
            accent: Color(hex: "#4F46E5"), accent2: Color(hex: "#7C3AED"),
            bg: Color(hex: "#0E101D"), surface: Color(hex: "#171A2E"), surface2: Color(hex: "#232744"),
            ink: Color(hex: "#F4F5FF"), muted: Color(hex: "#9398BF"), dark: true, icon: "envelope.fill",
            sidebarItems: [("Primary", "tray.fill"), ("VIP", "star.fill"), ("Scheduled", "clock.fill"), ("Archive", "archivebox.fill")],
            metrics: [("Response", "14 min", "Median"), ("Triaged", "94%", "Auto"), ("Unread", "4", "Priority")],
            style: "editorial"
        ),
        ThemeSpec(
            id: "xdr_dark", appName: "DaVinci Pro", headline: "4K HDR Master Grade", subtitle: "Pro Display XDR  |  1600 Nits Reference",
            accent: Color(hex: "#3B82F6"), accent2: Color(hex: "#10B981"),
            bg: Color(hex: "#0B0C10"), surface: Color(hex: "#15171F"), surface2: Color(hex: "#202431"),
            ink: Color(hex: "#F8FAFC"), muted: Color(hex: "#8E96AB"), dark: true, icon: "film.stack",
            sidebarItems: [("Color", "circle.hexagongrid.fill"), ("Scopes", "waveform.path.ecg"), ("Nodes", "point.3.connected.trianglepath.dotted"), ("Deliver", "arrow.up.right.square")],
            metrics: [("Peak", "1600", "Nits HDR"), ("Color", "Rec.2020", "10-bit"), ("Timeline", "60 fps", "ProRes")],
            style: "photo"
        ),
        ThemeSpec(
            id: "xdr_light", appName: "Studio CAD", headline: "Monolithic Chassis v5", subtitle: "Parametric Assembly  |  Anodized Aluminum",
            accent: Color(hex: "#2563EB"), accent2: Color(hex: "#64748B"),
            bg: Color(hex: "#F6F7FA"), surface: Color(hex: "#FFFFFF"), surface2: Color(hex: "#EAECEF"),
            ink: Color(hex: "#14161A"), muted: Color(hex: "#666C78"), dark: false, icon: "cube.transparent.fill",
            sidebarItems: [("Geometry", "cube"), ("Materials", "circle.lefthalf.filled"), ("Tolerance", "ruler"), ("Render", "camera.filters")],
            metrics: [("Tolerance", "0.01 mm", "CNC"), ("Parts", "64", "Locked"), ("Weight", "1.24 kg", "Balanced")],
            style: "studio"
        )
    ]
    return Dictionary(uniqueKeysWithValues: list.map { ($0.id, $0) })
}

// MARK: - Rich Center Stage Visuals

struct HeroVisualCard: View {
    let t: ThemeSpec

    var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 22, style: .continuous)
                .fill(t.surface)
                .overlay(
                    RoundedRectangle(cornerRadius: 22, style: .continuous)
                        .stroke(t.ink.opacity(t.dark ? 0.08 : 0.06), lineWidth: 1.5)
                )

            if t.style == "audio" {
                VStack(alignment: .leading, spacing: 18) {
                    HStack {
                        Label("4-Stem Spatial Bus", systemImage: "waveform")
                            .font(.system(size: 20, weight: .semibold))
                            .foregroundStyle(t.ink)
                        Spacer()
                        Text("02:18.42")
                            .font(.system(size: 18, weight: .bold, design: .monospaced))
                            .foregroundStyle(t.accent)
                            .padding(.horizontal, 14).padding(.vertical, 6)
                            .background(Capsule().fill(t.accent.opacity(0.16)))
                    }
                    ForEach(0..<4, id: \.self) { row in
                        HStack(spacing: 14) {
                            Text(["Lead Synth", "Sub Pulse", "Amber Pad", "Room Mic"][row])
                                .font(.system(size: 16, weight: .medium))
                                .foregroundStyle(t.muted)
                                .frame(width: 110, alignment: .leading)
                            HStack(spacing: 4) {
                                ForEach(0..<38, id: \.self) { i in
                                    let phase = Double(i) * 0.34 + Double(row) * 1.4
                                    let h = 14.0 + 36.0 * abs(sin(phase) * cos(phase * 0.45 + 0.4))
                                    Capsule()
                                        .fill(row == 2 ? t.accent2 : t.accent)
                                        .opacity(i < 24 ? 0.92 : 0.32)
                                        .frame(width: 7, height: h)
                                }
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                        }
                        .padding(.horizontal, 16).padding(.vertical, 10)
                        .background(RoundedRectangle(cornerRadius: 14, style: .continuous).fill(t.surface2))
                    }
                }
                .padding(24)
            } else if t.style == "analytics" {
                VStack(alignment: .leading, spacing: 20) {
                    HStack {
                        VStack(alignment: .leading, spacing: 4) {
                            Text("Growth Velocity")
                                .font(.system(size: 20, weight: .semibold)).foregroundStyle(t.ink)
                            Text("Smooth 30-day rolling performance")
                                .font(.system(size: 15, weight: .regular)).foregroundStyle(t.muted)
                        }
                        Spacer()
                        Text("+28.6%")
                            .font(.system(size: 20, weight: .bold))
                            .foregroundStyle(t.accent)
                            .padding(.horizontal, 16).padding(.vertical, 8)
                            .background(Capsule().fill(t.accent.opacity(0.14)))
                    }
                    GeometryReader { g in
                        let w = g.size.width, h = g.size.height
                        let pts: [CGFloat] = [0.72, 0.65, 0.68, 0.52, 0.56, 0.38, 0.42, 0.28, 0.31, 0.18, 0.22, 0.12]
                        ZStack {
                            // Subtle horizontal grid
                            ForEach(0..<4, id: \.self) { r in
                                Rectangle()
                                    .fill(t.ink.opacity(0.06))
                                    .frame(height: 1)
                                    .position(x: w / 2, y: h * CGFloat(r) / 3.0)
                            }
                            // Area fill
                            Path { p in
                                p.move(to: CGPoint(x: 0, y: h))
                                for (idx, py) in pts.enumerated() {
                                    let px = w * CGFloat(idx) / CGFloat(pts.count - 1)
                                    p.addLine(to: CGPoint(x: px, y: h * py))
                                }
                                p.addLine(to: CGPoint(x: w, y: h))
                                p.closeSubpath()
                            }
                            .fill(LinearGradient(colors: [t.accent.opacity(0.32), t.accent2.opacity(0.02)], startPoint: .top, endPoint: .bottom))

                            // Curve line
                            Path { p in
                                for (idx, py) in pts.enumerated() {
                                    let px = w * CGFloat(idx) / CGFloat(pts.count - 1)
                                    if idx == 0 { p.move(to: CGPoint(x: px, y: h * py)) }
                                    else { p.addLine(to: CGPoint(x: px, y: h * py)) }
                                }
                            }
                            .stroke(LinearGradient(colors: [t.accent, t.accent2], startPoint: .leading, endPoint: .trailing), style: StrokeStyle(lineWidth: 5, lineCap: .round, lineJoin: .round))

                            // Highlight node
                            Circle()
                                .fill(t.accent)
                                .frame(width: 16, height: 16)
                                .overlay(Circle().stroke(t.surface, lineWidth: 4))
                                .position(x: w * 9.0 / 11.0, y: h * pts[9])
                        }
                    }
                    .frame(maxHeight: .infinity)
                }
                .padding(26)
            } else if t.style == "code" {
                VStack(alignment: .leading, spacing: 14) {
                    HStack(spacing: 10) {
                        ForEach(["Renderer.swift", "GlassMaterial.metal", "BrandRamp.swift"], id: \.self) { tab in
                            Text(tab)
                                .font(.system(size: 15, weight: .semibold))
                                .foregroundStyle(tab == "Renderer.swift" ? t.ink : t.muted)
                                .padding(.horizontal, 14).padding(.vertical, 8)
                                .background(RoundedRectangle(cornerRadius: 10).fill(tab == "Renderer.swift" ? t.surface2 : Color.clear))
                        }
                        Spacer()
                    }
                    VStack(alignment: .leading, spacing: 10) {
                        codeLine("01", "struct ", "LiquidGlassStage: View {", t.accent, t.ink, t.muted)
                        codeLine("02", "    let ", "ramp: OKLCHBrandRamp", t.accent, t.accent2, t.muted)
                        codeLine("03", "    var ", "body: some View {", t.accent, t.ink, t.muted)
                        codeLine("04", "        ", "CanvasMesh(style: .glassFolds)", t.muted, t.accent2, t.muted)
                        codeLine("05", "            ", ".glassEffect(.regular, in: .rect(cornerRadius: 36))", t.muted, t.ink, t.muted)
                        codeLine("06", "            ", ".specularRim(intensity: 0.85)", t.muted, t.accent, t.muted)
                        codeLine("07", "    ", "}", t.muted, t.ink, t.muted)
                        codeLine("08", "", "}", t.muted, t.ink, t.muted)
                    }
                    .padding(20)
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                    .background(RoundedRectangle(cornerRadius: 16).fill(Color(hex: "#080B10")))
                }
                .padding(22)
            } else if t.style == "calculator" {
                HStack(spacing: 22) {
                    // Math Notes pane
                    VStack(alignment: .leading, spacing: 14) {
                        Text("Math Notes")
                            .font(.system(size: 20, weight: .bold)).foregroundStyle(t.ink)
                        VStack(alignment: .leading, spacing: 10) {
                            Text("radius = 48 px").font(.system(size: 18, weight: .medium, design: .monospaced)).foregroundStyle(t.muted)
                            Text("scale  = 3.0 x").font(.system(size: 18, weight: .medium, design: .monospaced)).foregroundStyle(t.muted)
                            Text("ratio  = 16 / 9").font(.system(size: 18, weight: .medium, design: .monospaced)).foregroundStyle(t.muted)
                            Divider()
                            HStack {
                                Text("canvas = 3840 x 2160")
                                    .font(.system(size: 21, weight: .bold, design: .monospaced))
                                    .foregroundStyle(t.accent)
                            }
                        }
                        Spacer()
                        HStack(spacing: 10) {
                            Capsule().fill(t.accent.opacity(0.16)).frame(width: 120, height: 34)
                                .overlay(Text("Live Graph").font(.system(size: 14, weight: .semibold)).foregroundStyle(t.accent))
                            Capsule().fill(t.surface2).frame(width: 110, height: 34)
                                .overlay(Text("Unit Sync").font(.system(size: 14, weight: .medium)).foregroundStyle(t.muted))
                        }
                    }
                    .padding(22)
                    .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                    .background(RoundedRectangle(cornerRadius: 18).fill(t.surface2.opacity(0.65)))

                    // Classic tactile keypad
                    VStack(spacing: 10) {
                        HStack {
                            Spacer()
                            Text("3,840.00")
                                .font(.system(size: 38, weight: .bold, design: .rounded))
                                .foregroundStyle(.white)
                        }
                        .padding(.horizontal, 14).padding(.vertical, 10)
                        let rows = [["AC", "+/-", "%", "/"], ["7", "8", "9", "x"], ["4", "5", "6", "-"], ["1", "2", "3", "+"]]
                        ForEach(rows, id: \.self) { r in
                            HStack(spacing: 10) {
                                ForEach(r.indices, id: \.self) { idx in
                                    let isOp = idx == 3
                                    Circle()
                                        .fill(isOp ? t.accent : Color.white.opacity(0.16))
                                        .frame(width: 52, height: 52)
                                        .overlay(Text(r[idx]).font(.system(size: 19, weight: .semibold)).foregroundStyle(.white))
                                }
                            }
                        }
                    }
                    .padding(18)
                    .background(RoundedRectangle(cornerRadius: 20, style: .continuous).fill(Color(hex: "#1C1C1E")))
                }
                .padding(22)
            } else {
                // Studio / Photo / Editorial hero canvas
                ZStack {
                    RoundedRectangle(cornerRadius: 18, style: .continuous)
                        .fill(
                            LinearGradient(colors: [t.accent.opacity(t.dark ? 0.45 : 0.16), t.accent2.opacity(t.dark ? 0.35 : 0.22)],
                                           startPoint: .topLeading, endPoint: .bottomTrailing)
                        )
                    VStack(spacing: 18) {
                        ZStack {
                            Circle()
                                .fill(RadialGradient(colors: [t.accent, t.accent2.opacity(0.45), .clear], center: .center, startRadius: 10, endRadius: 120))
                                .frame(width: 220, height: 220)
                            RoundedRectangle(cornerRadius: 34, style: .continuous)
                                .fill(LinearGradient(colors: [t.accent, t.accent2], startPoint: .topLeading, endPoint: .bottomTrailing))
                                .frame(width: 112, height: 112)
                                .overlay(
                                    Image(systemName: t.icon)
                                        .font(.system(size: 48, weight: .semibold))
                                        .foregroundStyle(.white)
                                )
                                .shadow(color: t.accent.opacity(0.35), radius: 22, y: 12)
                        }
                        HStack(spacing: 12) {
                            ForEach(["Display P3", "120 Hz ProMotion", "Liquid Glass"], id: \.self) { tag in
                                Text(tag)
                                    .font(.system(size: 15, weight: .semibold))
                                    .foregroundStyle(t.ink)
                                    .padding(.horizontal, 16).padding(.vertical, 8)
                                    .background(Capsule().fill(t.surface.opacity(t.dark ? 0.85 : 0.92)))
                            }
                        }
                    }
                }
                .padding(22)
            }
        }
    }

    func codeLine(_ num: String, _ kw: String, _ rest: String, _ c1: Color, _ c2: Color, _ cm: Color) -> some View {
        HStack(spacing: 0) {
            Text(num + "  ").foregroundStyle(cm.opacity(0.5))
            Text(kw).foregroundStyle(c1)
            Text(rest).foregroundStyle(c2)
        }
        .font(.system(size: 17, weight: .medium, design: .monospaced))
    }
}

// MARK: - Shared App Workspace Content (Used by Desktop & iPad Landscape)

struct AppWorkspaceBody: View {
    let t: ThemeSpec
    let width: CGFloat

    var body: some View {
        HStack(spacing: 24) {
            // Sidebar
            VStack(alignment: .leading, spacing: 14) {
                HStack(spacing: 12) {
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .fill(LinearGradient(colors: [t.accent, t.accent2], startPoint: .topLeading, endPoint: .bottomTrailing))
                        .frame(width: 44, height: 44)
                        .overlay(Image(systemName: t.icon).font(.system(size: 20, weight: .bold)).foregroundStyle(.white))
                    VStack(alignment: .leading, spacing: 2) {
                        Text(t.appName).font(.system(size: 20, weight: .bold)).foregroundStyle(t.ink)
                        Text("Studio Pro").font(.system(size: 14, weight: .medium)).foregroundStyle(t.muted)
                    }
                }
                .padding(.bottom, 12)

                ForEach(t.sidebarItems.indices, id: \.self) { idx in
                    let item = t.sidebarItems[idx]
                    HStack(spacing: 12) {
                        Image(systemName: item.1)
                            .font(.system(size: 18, weight: .semibold))
                            .foregroundStyle(idx == 0 ? .white : t.accent)
                            .frame(width: 26)
                        Text(item.0)
                            .font(.system(size: 18, weight: idx == 0 ? .semibold : .medium))
                            .foregroundStyle(idx == 0 ? .white : t.ink)
                        Spacer()
                    }
                    .padding(.horizontal, 16).padding(.vertical, 13)
                    .background(
                        RoundedRectangle(cornerRadius: 14, style: .continuous)
                            .fill(idx == 0 ? t.accent : Color.clear)
                    )
                }
                Spacer()

                // Compact color strip
                HStack(spacing: 10) {
                    Circle().fill(t.accent).frame(width: 24, height: 24)
                    Circle().fill(t.accent2).frame(width: 24, height: 24)
                    Circle().fill(t.ink.opacity(0.2)).frame(width: 24, height: 24)
                    Spacer()
                    Text("v4.0").font(.system(size: 14, weight: .semibold)).foregroundStyle(t.muted)
                }
                .padding(14)
                .background(RoundedRectangle(cornerRadius: 14, style: .continuous).fill(t.surface2))
            }
            .padding(22)
            .frame(width: width * 0.22)
            .background(RoundedRectangle(cornerRadius: 24, style: .continuous).fill(t.surface))

            // Main Content
            VStack(alignment: .leading, spacing: 22) {
                HStack {
                    VStack(alignment: .leading, spacing: 6) {
                        Text(t.headline)
                            .font(.system(size: 38, weight: .bold))
                            .foregroundStyle(t.ink)
                        Text(t.subtitle)
                            .font(.system(size: 18, weight: .medium))
                            .foregroundStyle(t.muted)
                    }
                    Spacer()
                    Text("Publish Live")
                        .font(.system(size: 18, weight: .semibold))
                        .foregroundStyle(.white)
                        .padding(.horizontal, 24).padding(.vertical, 13)
                        .background(Capsule().fill(t.accent))
                }

                // 3 KPI cards
                HStack(spacing: 18) {
                    ForEach(t.metrics.indices, id: \.self) { idx in
                        let m = t.metrics[idx]
                        VStack(alignment: .leading, spacing: 8) {
                            Text(m.0).font(.system(size: 16, weight: .medium)).foregroundStyle(t.muted)
                            Text(m.1).font(.system(size: 34, weight: .bold)).foregroundStyle(t.ink)
                            Text(m.2).font(.system(size: 15, weight: .semibold)).foregroundStyle(idx == 0 ? t.accent : t.accent2)
                        }
                        .padding(20)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(RoundedRectangle(cornerRadius: 20, style: .continuous).fill(t.surface))
                    }
                }

                HeroVisualCard(t: t)
                    .frame(maxHeight: .infinity)
            }
        }
        .padding(28)
    }
}

// MARK: - Desktop / MacBook Screen (authentic macOS menu bar clearing notch & ProLED pill)

struct DesktopScreenView: View {
    let t: ThemeSpec
    let width: CGFloat
    let height: CGFloat

    var body: some View {
        let isMacBook = height > 1150
        // Compensate for bezel.py 3 px screen bleed (3.0-4.0 px in 1920-wide source coords)
        // so visible top/bottom/left/right menu-bar padding stays strictly equal after compositing
        let bleedComp: CGFloat = isMacBook ? 4.0 : 3.5
        let visBarH: CGFloat = isMacBook ? 50.0 : 44.0
        let barH: CGFloat = visBarH + bleedComp
        let estGlyphH: CGFloat = 15.0
        let visGap: CGFloat = (visBarH - estGlyphH) / 2.0
        let sidePad: CGFloat = visGap + bleedComp
        VStack(spacing: 0) {
            // Authentic macOS menu bar (~4.3% height) keeping left menus & right status completely clear of center notch/pill
            HStack {
                HStack(spacing: 22) {
                    Image(systemName: "apple.logo").font(.system(size: 19, weight: .semibold))
                    Text(t.appName).font(.system(size: 19, weight: .bold))
                    Text("File").font(.system(size: 18, weight: .medium)).opacity(0.84)
                    Text("Edit").font(.system(size: 18, weight: .medium)).opacity(0.84)
                    Text("View").font(.system(size: 18, weight: .medium)).opacity(0.84)
                    Text("Studio").font(.system(size: 18, weight: .medium)).opacity(0.84)
                }
                Spacer()
                HStack(spacing: 18) {
                    Image(systemName: "wifi").font(.system(size: 17, weight: .semibold))
                    Image(systemName: "battery.100").font(.system(size: 19, weight: .medium))
                    Text("9:41").font(.system(size: 18, weight: .semibold))
                }
            }
            .foregroundStyle(t.ink)
            .padding(.horizontal, sidePad)
            .frame(height: visBarH)
            .padding(.top, bleedComp)
            .frame(height: barH, alignment: .bottom)
            .background(t.surface.opacity(t.dark ? 0.96 : 0.98))

            Rectangle()
                .fill(t.ink.opacity(t.dark ? 0.10 : 0.07))
                .frame(height: 1)

            AppWorkspaceBody(t: t, width: width)
                .frame(maxHeight: .infinity)
        }
        .frame(width: width, height: height)
        .background(t.bg)
    }
}

// MARK: - iPad Screen (Landscape & Portrait with generous corner-safe status bar)

struct IPadScreenView: View {
    let t: ThemeSpec
    let width: CGFloat
    let height: CGFloat

    var body: some View {
        let isPortrait = height > width
        VStack(spacing: 0) {
            // iPadOS status bar with generous horizontal corner clearance (>= 28 pt at 2x)
            HStack {
                HStack(spacing: 14) {
                    Text("9:41").font(.system(size: 21, weight: .semibold))
                    Text("Thu Dec 4").font(.system(size: 19, weight: .medium)).opacity(0.75)
                }
                Spacer()
                HStack(spacing: 14) {
                    Image(systemName: "wifi")
                    Text("100%")
                    Image(systemName: "battery.100")
                }.font(.system(size: 20, weight: .semibold))
            }
            .foregroundStyle(t.ink)
            .padding(.horizontal, 58)
            .padding(.top, 10)
            .frame(height: 58)

            if isPortrait {
                VStack(alignment: .leading, spacing: 22) {
                    HStack(spacing: 16) {
                        RoundedRectangle(cornerRadius: 16, style: .continuous)
                            .fill(LinearGradient(colors: [t.accent, t.accent2], startPoint: .topLeading, endPoint: .bottomTrailing))
                            .frame(width: 64, height: 64)
                            .overlay(Image(systemName: t.icon).font(.system(size: 28, weight: .bold)).foregroundStyle(.white))
                        VStack(alignment: .leading, spacing: 4) {
                            Text(t.appName).font(.system(size: 34, weight: .bold)).foregroundStyle(t.ink)
                            Text(t.subtitle).font(.system(size: 18, weight: .medium)).foregroundStyle(t.muted)
                        }
                        Spacer()
                    }
                    HStack(spacing: 16) {
                        ForEach(t.metrics.prefix(2).indices, id: \.self) { idx in
                            let m = t.metrics[idx]
                            VStack(alignment: .leading, spacing: 6) {
                                Text(m.0).font(.system(size: 17, weight: .medium)).foregroundStyle(t.muted)
                                Text(m.1).font(.system(size: 36, weight: .bold)).foregroundStyle(t.ink)
                                Text(m.2).font(.system(size: 16, weight: .semibold)).foregroundStyle(t.accent)
                            }
                            .padding(22)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(RoundedRectangle(cornerRadius: 22, style: .continuous).fill(t.surface))
                        }
                    }
                    HeroVisualCard(t: t)
                        .frame(maxHeight: .infinity)
                }
                .padding(32)
            } else {
                AppWorkspaceBody(t: t, width: width)
                    .frame(maxHeight: .infinity)
            }
        }
        .frame(width: width, height: height)
        .background(t.bg)
    }
}

// MARK: - iPhone Screen (Exact Dynamic Island & Punch Camera Centerline Alignment)

struct IPhoneScreenView: View {
    let t: ThemeSpec
    let width: CGFloat
    let height: CGFloat
    let compact: Bool

    var body: some View {
        // Measured bezel cutouts:
        //   Full iPhone (966x2101): Dynamic Island y=[35..120], exact mid = 77.5 px (3.69%), bottom = 120 px (5.71%)
        //   Closed Duo  (960x1396): Punch camera  y=[0..135],  x=[824..881] (85.9%..91.9%)
        VStack(spacing: 0) {
            if compact {
                // Closed Foldable iPhone Duo cover screen
                HStack {
                    Text("9:41")
                        .font(.system(size: 30, weight: .bold))
                    Spacer()
                    HStack(spacing: 12) {
                        Image(systemName: "cellularbars")
                        Image(systemName: "wifi")
                        Image(systemName: "battery.100")
                    }
                    .font(.system(size: 24, weight: .semibold))
                    .padding(.trailing, 152)
                }
                .foregroundStyle(t.ink)
                .padding(.leading, 56)
                .padding(.trailing, 32)
                .frame(height: 40)
                .padding(.top, 46)
                .padding(.bottom, 64)
            } else {
                // Standard Dynamic Island iPhone: status bar dead-centered on y = 77.5 px (top=55.5, h=44)
                HStack {
                    Text("9:41")
                        .font(.system(size: 33, weight: .bold))
                    Spacer()
                    HStack(spacing: 14) {
                        Image(systemName: "cellularbars")
                        Image(systemName: "wifi")
                        Image(systemName: "battery.100")
                    }
                    .font(.system(size: 27, weight: .semibold))
                }
                .foregroundStyle(t.ink)
                .padding(.horizontal, 68)
                .frame(height: 44)
                .padding(.top, 55.5)
                .padding(.bottom, 78.5) // Pushes App Header cleanly to y = 178 px (58 px below Dynamic Island bottom!)
            }

            VStack(spacing: compact ? 24 : 30) {
                // App header
                HStack(spacing: 20) {
                    RoundedRectangle(cornerRadius: 22, style: .continuous)
                        .fill(LinearGradient(colors: [t.accent, t.accent2], startPoint: .topLeading, endPoint: .bottomTrailing))
                        .frame(width: compact ? 84 : 94, height: compact ? 84 : 94)
                        .overlay(Image(systemName: t.icon).font(.system(size: compact ? 38 : 42, weight: .bold)).foregroundStyle(.white))
                    VStack(alignment: .leading, spacing: 6) {
                        Text(t.appName)
                            .font(.system(size: compact ? 42 : 46, weight: .bold))
                            .foregroundStyle(t.ink)
                        Text(t.headline)
                            .font(.system(size: compact ? 24 : 26, weight: .medium))
                            .foregroundStyle(t.muted)
                            .lineLimit(1)
                    }
                    Spacer()
                }
                .padding(.horizontal, 44)

                // Focal Hero Widget
                ZStack {
                    RoundedRectangle(cornerRadius: 40, style: .continuous)
                        .fill(LinearGradient(colors: [t.accent, t.accent2], startPoint: .topLeading, endPoint: .bottomTrailing))
                    VStack(alignment: .leading, spacing: 18) {
                        HStack {
                            Text(t.metrics[0].0.uppercased())
                                .font(.system(size: 22, weight: .bold))
                                .foregroundStyle(.white.opacity(0.85))
                            Spacer()
                            Image(systemName: t.icon)
                                .font(.system(size: 32, weight: .bold))
                                .foregroundStyle(.white)
                        }
                        Spacer()
                        Text(t.metrics[0].1)
                            .font(.system(size: compact ? 84 : 104, weight: .bold, design: .rounded))
                            .foregroundStyle(.white)
                        Text(t.subtitle)
                            .font(.system(size: compact ? 23 : 26, weight: .semibold))
                            .foregroundStyle(.white.opacity(0.9))
                    }
                    .padding(compact ? 36 : 44)
                }
                .frame(height: compact ? 360 : 510)
                .padding(.horizontal, 40)

                // Two metric cards
                HStack(spacing: 24) {
                    ForEach(1..<3, id: \.self) { idx in
                        let m = t.metrics[idx]
                        VStack(alignment: .leading, spacing: 10) {
                            Text(m.0).font(.system(size: 24, weight: .medium)).foregroundStyle(t.muted)
                            Text(m.1).font(.system(size: compact ? 44 : 52, weight: .bold)).foregroundStyle(t.ink)
                            Text(m.2).font(.system(size: 22, weight: .semibold)).foregroundStyle(t.accent)
                        }
                        .padding(compact ? 26 : 32)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(RoundedRectangle(cornerRadius: 34, style: .continuous).fill(t.surface))
                    }
                }
                .padding(.horizontal, 40)

                if !compact {
                    // Action rows
                    VStack(spacing: 18) {
                        ForEach(t.sidebarItems.prefix(3).indices, id: \.self) { idx in
                            let item = t.sidebarItems[idx]
                            HStack(spacing: 22) {
                                RoundedRectangle(cornerRadius: 18, style: .continuous)
                                    .fill(t.accent.opacity(0.15))
                                    .frame(width: 66, height: 66)
                                    .overlay(Image(systemName: item.1).font(.system(size: 29, weight: .semibold)).foregroundStyle(t.accent))
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(item.0).font(.system(size: 29, weight: .semibold)).foregroundStyle(t.ink)
                                    Text(idx == 0 ? "Active now" : "Synced across devices").font(.system(size: 22, weight: .medium)).foregroundStyle(t.muted)
                                }
                                Spacer()
                                Image(systemName: "chevron.right").font(.system(size: 24, weight: .bold)).foregroundStyle(t.muted)
                            }
                            .padding(22)
                            .background(RoundedRectangle(cornerRadius: 30, style: .continuous).fill(t.surface))
                        }
                    }
                    .padding(.horizontal, 40)
                }
            }

            Spacer()

            // Home indicator
            Capsule()
                .fill(t.ink.opacity(0.28))
                .frame(width: 280, height: 11)
                .padding(.bottom, 22)
        }
        .frame(width: width, height: height)
        .background(t.bg)
    }
}

// MARK: - Crisp Rectangular Native UI Cards for render-stack & render-peek (Board 04)

struct StackCardCommandPalette: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            HStack(spacing: 14) {
                Image(systemName: "magnifyingglass")
                    .font(.system(size: 26, weight: .semibold))
                    .foregroundStyle(Color(hex: "#1219ED"))
                Text("Export Bento Showcase")
                    .font(.system(size: 28, weight: .semibold))
                    .foregroundStyle(Color(hex: "#1D1D1F"))
                Spacer()
                Text("⌘K")
                    .font(.system(size: 20, weight: .semibold, design: .rounded))
                    .foregroundStyle(Color(hex: "#6E6E73"))
                    .padding(.horizontal, 14).padding(.vertical, 6)
                    .background(RoundedRectangle(cornerRadius: 10).fill(Color(hex: "#F2F3F7")))
            }
            .padding(.horizontal, 22).padding(.vertical, 16)
            .background(RoundedRectangle(cornerRadius: 18, style: .continuous).fill(Color(hex: "#F5F6FA")))

            VStack(spacing: 12) {
                HStack(spacing: 16) {
                    RoundedRectangle(cornerRadius: 12).fill(.white.opacity(0.22)).frame(width: 48, height: 48)
                        .overlay(Image(systemName: "square.and.arrow.up.fill").font(.system(size: 22, weight: .bold)).foregroundStyle(.white))
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Render 4K Keynote Bento").font(.system(size: 24, weight: .semibold)).foregroundStyle(.white)
                        Text("3840 x 2160  |  Display P3").font(.system(size: 17, weight: .medium)).foregroundStyle(.white.opacity(0.84))
                    }
                    Spacer()
                    Text("Return").font(.system(size: 18, weight: .semibold)).foregroundStyle(.white.opacity(0.92))
                }
                .padding(.horizontal, 20).padding(.vertical, 16)
                .background(RoundedRectangle(cornerRadius: 18, style: .continuous).fill(Color(hex: "#1219ED")))

                HStack(spacing: 16) {
                    RoundedRectangle(cornerRadius: 12).fill(Color(hex: "#E6EAFF")).frame(width: 48, height: 48)
                        .overlay(Image(systemName: "slider.horizontal.3").font(.system(size: 22, weight: .semibold)).foregroundStyle(Color(hex: "#1219ED")))
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Auto-Curate Brand Palette").font(.system(size: 23, weight: .semibold)).foregroundStyle(Color(hex: "#1D1D1F"))
                        Text("OKLCH ramps + WCAG contrast").font(.system(size: 17, weight: .medium)).foregroundStyle(Color(hex: "#6E6E73"))
                    }
                    Spacer()
                    Text("⇧⌘C").font(.system(size: 18, weight: .semibold)).foregroundStyle(Color(hex: "#6E6E73"))
                }
                .padding(.horizontal, 20).padding(.vertical, 14)
                .background(RoundedRectangle(cornerRadius: 18, style: .continuous).fill(Color(hex: "#F8F9FC")))

                HStack(spacing: 16) {
                    RoundedRectangle(cornerRadius: 12).fill(Color(hex: "#E8FBF2")).frame(width: 48, height: 48)
                        .overlay(Image(systemName: "checkmark.seal.fill").font(.system(size: 22, weight: .semibold)).foregroundStyle(Color(hex: "#10B981")))
                    Text("Verify Optical Rim Refraction").font(.system(size: 23, weight: .semibold)).foregroundStyle(Color(hex: "#1D1D1F"))
                    Spacer()
                    Text("⌘R").font(.system(size: 18, weight: .semibold)).foregroundStyle(Color(hex: "#6E6E73"))
                }
                .padding(.horizontal, 20).padding(.vertical, 14)
                .background(RoundedRectangle(cornerRadius: 18, style: .continuous).fill(Color(hex: "#F8F9FC")))
            }
        }
        .padding(32)
        .frame(width: 820, height: 520)
        .background(
            RoundedRectangle(cornerRadius: 36, style: .continuous)
                .fill(Color.white)
                .overlay(RoundedRectangle(cornerRadius: 36, style: .continuous).stroke(Color.black.opacity(0.08), lineWidth: 2))
        )
        .padding(48)
    }
}

struct StackCardAudioMeter: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 22) {
            HStack {
                HStack(spacing: 14) {
                    RoundedRectangle(cornerRadius: 14).fill(Color(hex: "#FF9900")).frame(width: 48, height: 48)
                        .overlay(Image(systemName: "waveform").font(.system(size: 24, weight: .bold)).foregroundStyle(Color(hex: "#0D0D0F")))
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Spatial Master Bus").font(.system(size: 26, weight: .bold)).foregroundStyle(.white)
                        Text("32-bit Float  |  96 kHz").font(.system(size: 17, weight: .medium)).foregroundStyle(Color(hex: "#9CA3AF"))
                    }
                }
                Spacer()
                Text("-14.0 LUFS")
                    .font(.system(size: 20, weight: .bold, design: .monospaced))
                    .foregroundStyle(Color(hex: "#FF9900"))
                    .padding(.horizontal, 16).padding(.vertical, 8)
                    .background(Capsule().fill(Color(hex: "#FF9900").opacity(0.18)))
            }

            HStack(spacing: 8) {
                ForEach(0..<28, id: \.self) { i in
                    let h = 42.0 + 135.0 * abs(sin(Double(i) * 0.42) * cos(Double(i) * 0.21 + 0.3))
                    Capsule()
                        .fill(i > 18 ? Color(hex: "#FF9900") : Color(hex: "#10B981"))
                        .frame(width: 18, height: h)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .padding(22)
            .background(RoundedRectangle(cornerRadius: 22, style: .continuous).fill(Color(hex: "#181A20")))

            HStack {
                Text("Peak Headroom: +1.2 dB").font(.system(size: 19, weight: .semibold)).foregroundStyle(Color(hex: "#D1D5DB"))
                Spacer()
                Text("Zero Clipping").font(.system(size: 19, weight: .semibold)).foregroundStyle(Color(hex: "#10B981"))
            }
        }
        .padding(34)
        .frame(width: 820, height: 520)
        .background(
            RoundedRectangle(cornerRadius: 36, style: .continuous)
                .fill(Color(hex: "#101217"))
                .overlay(RoundedRectangle(cornerRadius: 36, style: .continuous).stroke(Color.white.opacity(0.10), lineWidth: 2))
        )
        .padding(48)
    }
}

struct StackCardColorTokens: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 22) {
            HStack {
                Text("OKLCH Brand Ramp").font(.system(size: 28, weight: .bold)).foregroundStyle(Color(hex: "#1D1D1F"))
                Spacer()
                Text("WCAG AAA").font(.system(size: 18, weight: .bold)).foregroundStyle(Color(hex: "#047857"))
                    .padding(.horizontal, 16).padding(.vertical, 8)
                    .background(Capsule().fill(Color(hex: "#D1FAE5")))
            }
            HStack(spacing: 16) {
                ForEach([("#1219ED", "Primary"), ("#3B82F6", "Electric"), ("#10B981", "Emerald"), ("#FF9900", "Amber")], id: \.0) { hex, name in
                    VStack(alignment: .leading, spacing: 10) {
                        RoundedRectangle(cornerRadius: 20, style: .continuous).fill(Color(hex: hex))
                            .frame(height: 220)
                        Text(name).font(.system(size: 20, weight: .semibold)).foregroundStyle(Color(hex: "#1D1D1F"))
                        Text(hex).font(.system(size: 16, weight: .medium, design: .monospaced)).foregroundStyle(Color(hex: "#6E6E73"))
                    }
                    .frame(maxWidth: .infinity)
                }
            }
            Spacer()
        }
        .padding(34)
        .frame(width: 820, height: 520)
        .background(
            RoundedRectangle(cornerRadius: 36, style: .continuous)
                .fill(Color(hex: "#F4F6FF"))
                .overlay(RoundedRectangle(cornerRadius: 36, style: .continuous).stroke(Color(hex: "#1219ED").opacity(0.14), lineWidth: 2))
        )
        .padding(48)
    }
}

struct PeekInspectorCard: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 28) {
            HStack(spacing: 16) {
                ForEach(["#1219ED", "#3B82F6", "#06B6D4", "#8B5CF6"], id: \.self) { hex in
                    RoundedRectangle(cornerRadius: 24, style: .continuous)
                        .fill(Color(hex: hex))
                        .frame(height: 112)
                }
            }
            VStack(spacing: 22) {
                sliderRow("Optical Hue", "224 deg", 0.68, Color(hex: "#1219ED"))
                sliderRow("Chroma Energy", "88%", 0.84, Color(hex: "#06B6D4"))
                sliderRow("Glass Rim Contrast", "94%", 0.91, Color(hex: "#8B5CF6"))
            }
            HStack(spacing: 14) {
                Text("Display P3").font(.system(size: 22, weight: .semibold)).foregroundStyle(.white)
                    .padding(.horizontal, 22).padding(.vertical, 12)
                    .background(Capsule().fill(Color(hex: "#1219ED")))
                Text("Liquid Glass").font(.system(size: 22, weight: .semibold)).foregroundStyle(Color(hex: "#1D1D1F"))
                    .padding(.horizontal, 22).padding(.vertical, 12)
                    .background(Capsule().fill(Color(hex: "#EEF1FA")))
                Spacer()
            }
        }
        .padding(42)
        .frame(width: 860, height: 680)
        .background(Color.white)
    }

    func sliderRow(_ title: String, _ val: String, _ frac: CGFloat, _ tint: Color) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text(title).font(.system(size: 26, weight: .semibold)).foregroundStyle(Color(hex: "#1D1D1F"))
                Spacer()
                Text(val).font(.system(size: 26, weight: .bold, design: .monospaced)).foregroundStyle(Color(hex: "#1D1D1F"))
            }
            GeometryReader { g in
                ZStack(alignment: .leading) {
                    Capsule().fill(Color(hex: "#E6E9F2")).frame(height: 16)
                    Capsule().fill(tint).frame(width: g.size.width * frac, height: 16)
                    Circle().fill(.white).frame(width: 34, height: 34)
                        .overlay(Circle().stroke(tint, lineWidth: 4))
                        .offset(x: g.size.width * frac - 17)
                }
            }
            .frame(height: 34)
        }
    }
}

struct EmberGradingCard: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            HStack {
                HStack(spacing: 12) {
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .fill(LinearGradient(colors: [Color(hex: "#FF9900"), Color(hex: "#EA580C")], startPoint: .topLeading, endPoint: .bottomTrailing))
                        .frame(width: 42, height: 42)
                        .overlay(Image(systemName: "camera.aperture").font(.system(size: 20, weight: .bold)).foregroundStyle(.white))
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Ember Color Grade").font(.system(size: 23, weight: .bold)).foregroundStyle(.white)
                        Text("ProRAW 48 MP  |  ACEScg").font(.system(size: 15, weight: .medium)).foregroundStyle(Color(hex: "#A8998B"))
                    }
                }
                Spacer()
                Text("HDR10")
                    .font(.system(size: 15, weight: .bold, design: .monospaced))
                    .foregroundStyle(Color(hex: "#FBBF24"))
                    .padding(.horizontal, 12).padding(.vertical, 6)
                    .background(Capsule().fill(Color(hex: "#FF9900").opacity(0.20)))
            }

            // Luminous warm histogram / tone curve stage
            GeometryReader { g in
                let w = g.size.width, h = g.size.height
                let curve: [CGFloat] = [0.88, 0.78, 0.64, 0.56, 0.44, 0.36, 0.25, 0.16, 0.10]
                ZStack {
                    RoundedRectangle(cornerRadius: 18, style: .continuous)
                        .fill(Color(hex: "#1E1915"))
                    ForEach(1..<4, id: \.self) { row in
                        Rectangle()
                            .fill(Color.white.opacity(0.06))
                            .frame(height: 1)
                            .position(x: w / 2, y: h * CGFloat(row) / 4.0)
                    }
                    Path { p in
                        p.move(to: CGPoint(x: 16, y: h - 14))
                        for (i, cy) in curve.enumerated() {
                            let px = 16 + (w - 32) * CGFloat(i) / CGFloat(curve.count - 1)
                            p.addLine(to: CGPoint(x: px, y: 14 + (h - 28) * cy))
                        }
                        p.addLine(to: CGPoint(x: w - 16, y: h - 14))
                        p.closeSubpath()
                    }
                    .fill(LinearGradient(colors: [Color(hex: "#FF9900").opacity(0.42), Color(hex: "#EA580C").opacity(0.04)], startPoint: .top, endPoint: .bottom))

                    Path { p in
                        for (i, cy) in curve.enumerated() {
                            let px = 16 + (w - 32) * CGFloat(i) / CGFloat(curve.count - 1)
                            let py = 14 + (h - 28) * cy
                            if i == 0 { p.move(to: CGPoint(x: px, y: py)) }
                            else { p.addLine(to: CGPoint(x: px, y: py)) }
                        }
                    }
                    .stroke(LinearGradient(colors: [Color(hex: "#EA580C"), Color(hex: "#FF9900"), Color(hex: "#FBBF24")], startPoint: .leading, endPoint: .trailing), style: StrokeStyle(lineWidth: 4.5, lineCap: .round, lineJoin: .round))

                    Circle()
                        .fill(Color(hex: "#FBBF24"))
                        .frame(width: 16, height: 16)
                        .overlay(Circle().stroke(Color(hex: "#14110E"), lineWidth: 3.5))
                        .position(x: 16 + (w - 32) * 0.75, y: 14 + (h - 28) * curve[6])
                }
            }
            .frame(height: 186)

            VStack(spacing: 14) {
                gradeSlider("Exposure", "+0.85 EV", 0.72, Color(hex: "#FF9900"))
                gradeSlider("Warmth", "5600 K", 0.64, Color(hex: "#FBBF24"))
                gradeSlider("Shadows", "+18%", 0.56, Color(hex: "#EA580C"))
            }

            HStack(spacing: 10) {
                Text("Film LUT").font(.system(size: 16, weight: .semibold)).foregroundStyle(Color(hex: "#14110E"))
                    .padding(.horizontal, 16).padding(.vertical, 8)
                    .background(Capsule().fill(Color(hex: "#FF9900")))
                Text("Display P3").font(.system(size: 16, weight: .semibold)).foregroundStyle(.white)
                    .padding(.horizontal, 16).padding(.vertical, 8)
                    .background(Capsule().fill(Color(hex: "#29231E")))
                Spacer()
                Text("14.2 EV").font(.system(size: 16, weight: .bold, design: .monospaced)).foregroundStyle(Color(hex: "#FBBF24"))
            }
        }
        .padding(28)
        .frame(width: 620, height: 596)
        .background(Color(hex: "#14110E"))
    }

    func gradeSlider(_ title: String, _ val: String, _ frac: CGFloat, _ tint: Color) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(title).font(.system(size: 17, weight: .semibold)).foregroundStyle(Color(hex: "#FFF8F1"))
                Spacer()
                Text(val).font(.system(size: 17, weight: .bold, design: .monospaced)).foregroundStyle(tint)
            }
            GeometryReader { g in
                ZStack(alignment: .leading) {
                    Capsule().fill(Color(hex: "#2A241F")).frame(height: 10)
                    Capsule().fill(tint).frame(width: g.size.width * frac, height: 10)
                    Circle().fill(.white).frame(width: 22, height: 22)
                        .overlay(Circle().stroke(tint, lineWidth: 3))
                        .offset(x: g.size.width * frac - 11)
                }
            }
            .frame(height: 22)
        }
    }
}

struct EmberSquircleIcon: View {
    let symbol: String
    let c1: String
    let c2: String
    let size: CGFloat

    var body: some View {
        let pad = max(12, size * 0.06)
        let inner = size - pad * 2
        ZStack {
            RoundedRectangle(cornerRadius: inner * 0.225, style: .continuous)
                .fill(LinearGradient(colors: [Color(hex: c1), Color(hex: c2)], startPoint: .topLeading, endPoint: .bottomTrailing))
                .overlay(
                    RoundedRectangle(cornerRadius: inner * 0.225, style: .continuous)
                        .stroke(LinearGradient(colors: [.white.opacity(0.38), .white.opacity(0.04)], startPoint: .top, endPoint: .bottom), lineWidth: max(2, inner * 0.012))
                )
            Image(systemName: symbol)
                .font(.system(size: inner * 0.44, weight: .semibold))
                .foregroundStyle(.white)
                .shadow(color: Color.black.opacity(0.24), radius: inner * 0.04, y: inner * 0.025)
        }
        .frame(width: inner, height: inner)
        .frame(width: size, height: size)
    }
}

// MARK: - Render & Export

@MainActor
func renderView<V: View>(_ view: V, width: Int, height: Int, outPath: String) {
    let renderer = ImageRenderer(content: view)
    renderer.scale = 1.0
    renderer.proposedSize = ProposedViewSize(width: CGFloat(width), height: CGFloat(height))
    guard let cg = renderer.cgImage else {
        fputs("Failed to render \(outPath)\n", stderr)
        exit(1)
    }
    let url = URL(fileURLWithPath: outPath) as CFURL
    guard let dst = CGImageDestinationCreateWithURL(url, "public.png" as CFString, 1, nil) else {
        fputs("Failed to open \(outPath)\n", stderr)
        exit(1)
    }
    CGImageDestinationAddImage(dst, cg, nil)
    CGImageDestinationFinalize(dst)
}

@MainActor
func main() {
    let app = NSApplication.shared
    app.setActivationPolicy(.prohibited)

    guard CommandLine.arguments.count >= 2 else {
        fputs("usage: render_screens <out_dir>\n", stderr)
        exit(64)
    }
    let outDir = CommandLine.arguments[1]
    try? FileManager.default.createDirectory(atPath: outDir, withIntermediateDirectories: true)
    let themes = makeThemes()

    // Desktop 16:9 (1920x1080) for iMac M4 & Studio Display XDR
    for key in ["silver", "blue", "green", "yellow", "orange", "pink", "purple", "xdr_light", "xdr_dark"] {
        let t = themes[key]!
        renderView(DesktopScreenView(t: t, width: 1920, height: 1080), width: 1920, height: 1080, outPath: "\(outDir)/desktop_\(key).png")
    }
    // MacBook 16:10 (1920x1248) for MacBook Neo, Air M5, Pro 16" ProLED
    for key in ["silver", "pink", "citrus", "indigo", "midnight", "starlight", "sky", "blue", "orange"] {
        let t = themes[key]!
        renderView(DesktopScreenView(t: t, width: 1920, height: 1248), width: 1920, height: 1248, outPath: "\(outDir)/macbook_\(key).png")
    }
    // iPad Landscape (1688x1266)
    for key in ["midnight", "silver", "purple", "starlight", "sky", "blue", "pink", "yellow"] {
        let t = themes[key]!
        renderView(IPadScreenView(t: t, width: 1688, height: 1266), width: 1688, height: 1266, outPath: "\(outDir)/ipad_\(key).png")
    }
    // iPad Portrait (966x1286)
    renderView(IPadScreenView(t: themes["midnight"]!, width: 966, height: 1286), width: 966, height: 1286, outPath: "\(outDir)/ipad_portrait_dark.png")

    // iPhone Vertical (966x2101)
    for key in ["midnight", "silver", "sky", "pink", "blue", "green", "purple", "orange"] {
        let t = themes[key]!
        renderView(IPhoneScreenView(t: t, width: 966, height: 2101, compact: false), width: 966, height: 2101, outPath: "\(outDir)/iphone_\(key).png")
    }
    // iPhone Duo Open Landscape (1722x1212) & Closed Compact Portrait (960x1396)
    renderView(IPadScreenView(t: themes["midnight"]!, width: 1722, height: 1212), width: 1722, height: 1212, outPath: "\(outDir)/duo_night_open.png")
    renderView(IPhoneScreenView(t: themes["midnight"]!, width: 960, height: 1396, compact: true), width: 960, height: 1396, outPath: "\(outDir)/duo_night_closed.png")
    renderView(IPadScreenView(t: themes["silver"]!, width: 1722, height: 1212), width: 1722, height: 1212, outPath: "\(outDir)/duo_star_open.png")
    renderView(IPhoneScreenView(t: themes["silver"]!, width: 960, height: 1396, compact: true), width: 960, height: 1396, outPath: "\(outDir)/duo_star_closed.png")

    // Board 03 & 04 crisp native UI cards & Ember squircle icons
    renderView(StackCardCommandPalette(), width: 916, height: 616, outPath: "\(outDir)/stack_card_1.png")
    renderView(StackCardAudioMeter(), width: 916, height: 616, outPath: "\(outDir)/stack_card_2.png")
    renderView(StackCardColorTokens(), width: 916, height: 616, outPath: "\(outDir)/stack_card_3.png")
    renderView(PeekInspectorCard(), width: 860, height: 680, outPath: "\(outDir)/peek_inspector_raw.png")
    renderView(EmberGradingCard(), width: 620, height: 596, outPath: "\(outDir)/ember_grading.png")
    renderView(EmberSquircleIcon(symbol: "camera.aperture", c1: "#FF9900", c2: "#EA580C", size: 512), width: 512, height: 512, outPath: "\(outDir)/ember_app_icon.png")
    renderView(EmberSquircleIcon(symbol: "sun.max.fill", c1: "#F59E0B", c2: "#D97706", size: 268), width: 268, height: 268, outPath: "\(outDir)/ember_tool_1.png")
    renderView(EmberSquircleIcon(symbol: "slider.horizontal.3", c1: "#F97316", c2: "#EA580C", size: 268), width: 268, height: 268, outPath: "\(outDir)/ember_tool_2.png")
    renderView(EmberSquircleIcon(symbol: "camera.filters", c1: "#FB7185", c2: "#E11D48", size: 268), width: 268, height: 268, outPath: "\(outDir)/ember_tool_3.png")
    renderView(EmberSquircleIcon(symbol: "cube.fill", c1: "#FBBF24", c2: "#EA580C", size: 268), width: 268, height: 268, outPath: "\(outDir)/ember_tool_4.png")

    print("render_screens: wrote all native SwiftUI screens to \(outDir)")
}

MainActor.assumeIsolated {
    main()
}
'''


def run(cmd, cwd=None, env=None, quiet=True):
    res = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        env=env,
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(
            f"Command failed ({res.returncode}): {' '.join(map(str, cmd))}\n"
            f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )
    return res.stdout


def img_size(path):
    with Image.open(path) as im:
        return im.size


def fit_layer(path, box_x, box_y, box_w, box_h, shadow=None, radius=None, allow_edge_bleed=False):
    """Compute a <= 1.0 uniform-scale compose layer centered inside (box_x, box_y, box_w, box_h)."""
    iw, ih = img_size(path)
    k = min(1.0, box_w / iw, box_h / ih)
    dw, dh = iw * k, ih * k
    x = round(box_x + (box_w - dw) / 2.0, 2)
    y = round(box_y + (box_h - dh) / 2.0, 2)
    lay = {"image": str(path), "scale": round(k, 6), "at": [x, y]}
    if shadow is not None:
        lay["shadow"] = shadow
    if radius is not None:
        lay["radius"] = radius
    if allow_edge_bleed:
        lay["allow_edge_bleed"] = True
    return lay


def header_tiles(canvas_w, title, subtitle, badge_right=""):
    tiles = [
        {
            "id": "hdr-title",
            "kind": "wall",
            "rect": [48, 22, canvas_w - 96, 56],
            "headline": {
                "text": title,
                "px": 46,
                "weight": "bold",
                "color": INK_DARK,
                "align": "left",
                "pos": "top",
                "inset": 0,
                "inset_x": 0,
            },
        },
        {
            "id": "hdr-sub",
            "kind": "wall",
            "rect": [48, 76, canvas_w - 96, 36],
            "label": {
                "text": subtitle,
                "px": 24,
                "weight": "medium",
                "color": INK_MUTED,
                "align": "left",
                "pos": "top",
                "inset": 0,
                "inset_x": 0,
            },
        },
    ]
    if badge_right:
        tiles.append(
            {
                "id": "hdr-badge",
                "kind": "wall",
                "rect": [canvas_w - 948, 34, 900, 44],
                "label": {
                    "text": badge_right,
                    "px": 23,
                    "weight": "semibold",
                    "color": INK_MUTED,
                    "align": "right",
                    "pos": "top",
                    "inset": 0,
                    "inset_x": 0,
                },
            }
        )
    return tiles


def section_label_tile(tid, x, y, w, text, right_text=""):
    out = [
        {
            "id": tid,
            "kind": "wall",
            "rect": [x, y, w, 34],
            "label": {
                "text": text,
                "px": 24,
                "weight": "semibold",
                "color": INK_DARK,
                "align": "left",
                "pos": "top",
                "inset": 0,
                "inset_x": 0,
            },
        }
    ]
    if right_text:
        out.append(
            {
                "id": tid + "-r",
                "kind": "wall",
                "rect": [x, y + 2, w, 32],
                "label": {
                    "text": right_text,
                    "px": 20,
                    "weight": "medium",
                    "color": INK_MUTED,
                    "align": "right",
                    "pos": "top",
                    "inset": 0,
                    "inset_x": 0,
                },
            }
        )
    return out


def compose_board(layout_dict, out_png, tag):
    layout_path = WORK_DIR / f"layout-{tag}.json"
    layout_path.write_text(json.dumps(layout_dict, indent=2))
    run([str(BIN_DIR / "compose"), str(layout_path), str(out_png)])
    w, h = img_size(out_png)
    print(f"[OK] {out_png.name} ({w}x{h})")


def ensure_screens():
    screens_dir = WORK_DIR / "screens"
    sentinel = screens_dir / "ember_tool_4.png"
    if sentinel.exists():
        return screens_dir
    screens_dir.mkdir(parents=True, exist_ok=True)
    swift_src = WORK_DIR / "render_screens.swift"
    swift_bin = WORK_DIR / "render_screens"
    swift_src.write_text(SWIFT_SCREEN_RENDERER)
    run(
        [
            "swiftc",
            "-O",
            str(swift_src),
            "-o",
            str(swift_bin),
            "-framework",
            "AppKit",
            "-framework",
            "SwiftUI",
            "-framework",
            "CoreGraphics",
            "-framework",
            "ImageIO",
        ]
    )
    run([str(swift_bin), str(screens_dir)])
    return screens_dir


def bezel_composite(screen_path, bezel_id, cutout, out_path, width=None, pad=16):
    if out_path.exists():
        return out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "python3",
        str(TOOLS_DIR / "bezel.py"),
        "composite",
        "--bezel",
        bezel_id,
        "--screenshot-cutout",
        cutout,
        "--pad",
        str(pad),
    ]
    if width:
        cmd += ["--width", str(width)]
    cmd += [str(screen_path), str(out_path)]
    run(cmd)
    return out_path


def bezel_composite_duo(screen_l, screen_r, bezel_l, bezel_r, layout, out_path, width=1080, pad=18):
    if out_path.exists():
        return out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "python3",
        str(TOOLS_DIR / "bezel.py"),
        "composite-duo",
        "--bezel-left",
        bezel_l,
        "--bezel-right",
        bezel_r,
        "--screenshot-cutout-left",
        "dynamic-island",
        "--screenshot-cutout-right",
        "dynamic-island",
        "--layout",
        layout,
        "--width",
        str(width),
        "--pad",
        str(pad),
        str(screen_l),
        str(screen_r),
        str(out_path),
    ]
    run(cmd)
    return out_path


# ---------------------------------------------------------------------------
# BOARD 1: Hardware Gallery - Mac & iPad (28 bezels)
# ---------------------------------------------------------------------------
def build_board_1(screens_dir):
    print("Building Preview 01: Hardware Mac & iPad...")
    bz_dir = WORK_DIR / "bezels-01"
    bz_dir.mkdir(parents=True, exist_ok=True)

    imac_specs = [
        ("imac-silver", "desktop_silver.png", "notchless", "Silver"),
        ("imac-blue", "desktop_blue.png", "notchless", "Blue"),
        ("imac-green", "desktop_green.png", "notchless", "Green"),
        ("imac-yellow", "desktop_yellow.png", "notchless", "Yellow"),
        ("imac-orange", "desktop_orange.png", "notchless", "Orange"),
        ("imac-pink", "desktop_pink.png", "notchless", "Pink"),
        ("imac-purple", "desktop_purple.png", "notchless", "Purple"),
    ]
    neo_specs = [
        ("macbook-neo-silver", "macbook_silver.png", "notchless", "Silver"),
        ("macbook-neo-blush", "macbook_pink.png", "notchless", "Blush"),
        ("macbook-neo-citrus", "macbook_citrus.png", "notchless", "Citrus"),
        ("macbook-neo-indigo", "macbook_indigo.png", "notchless", "Indigo"),
    ]
    air_specs = [
        ("macbook-air-midnight", "macbook_midnight.png", "notch", "Midnight"),
        ("macbook-air-starlight", "macbook_starlight.png", "notch", "Starlight"),
        ("macbook-air-silver", "macbook_silver.png", "notch", "Silver"),
        ("macbook-air-sky-blue", "macbook_sky.png", "notch", "Sky Blue"),
    ]
    pro_specs = [
        ("mbp16-proled-black", str(screens_dir / "macbook_orange.png"), "proled", 'MacBook Pro 16" ProLED (Space Black)'),
        ("mbp16-proled-silver", str(screens_dir / "macbook_silver.png"), "proled", 'MacBook Pro 16" ProLED (Silver)'),
        ("studio-xdr-light", str(screens_dir / "desktop_xdr_light.png"), "notchless", "Studio Display XDR (Silver)"),
        ("studio-xdr-dark", str(screens_dir / "desktop_xdr_dark.png"), "notchless", "Studio Display XDR (Dark)"),
    ]
    ipad_row1 = [
        ("ipad-pro-space-black", "ipad_midnight.png", "notchless", 'iPad Pro 13" Space Black'),
        ("ipad-pro-silver", "ipad_silver.png", "notchless", 'iPad Pro 13" Silver'),
        ("ipad-air-purple", "ipad_purple.png", "notchless", 'iPad Air 13" Purple'),
        ("ipad-air-starlight", "ipad_starlight.png", "notchless", 'iPad Air 13" Starlight'),
        ("ipad-air-blue", "ipad_sky.png", "notchless", 'iPad Air 13" Blue'),
    ]
    ipad_row2 = [
        ("ipad-blue", "ipad_blue.png", "notchless", "iPad A16 Blue"),
        ("ipad-pink", "ipad_pink.png", "notchless", "iPad A16 Pink"),
        ("ipad-yellow", "ipad_yellow.png", "notchless", "iPad A16 Yellow"),
        ("ipad-pro-space-black-portrait", "ipad_portrait_dark.png", "notchless", 'iPad Pro 13" Portrait'),
    ]

    jobs = []
    for bid, scr, cut, _ in imac_specs + neo_specs + air_specs + ipad_row1 + ipad_row2:
        jobs.append((screens_dir / scr, bid, cut, bz_dir / f"{bid}.png", 900))
    for bid, scr, cut, _ in pro_specs:
        jobs.append((Path(scr), bid, cut, bz_dir / f"{bid}.png", 1100))

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(bezel_composite, s, b, c, o, w) for s, b, c, o, w in jobs]
        for f in futs:
            f.result()

    W, H = 3600, 2600
    M = 48
    tiles = header_tiles(
        W,
        "BentoKit v4 Hardware Bezels: Mac & iPad",
        "28 photorealistic Apple hardware frames composited with real UI screens via tools/bezel.py composite",
        "preview-01-hardware-mac-ipad.png",
    )

    # Row 1: 7 iMacs
    tiles += section_label_tile("sec-imac", M, 122, W - 2 * M, 'iMac 24" M4 (7 Colorways)', "cutout: notchless")
    y1, h1, gap = 160, 444, 20
    cw1 = (W - 2 * M - 6 * gap) / 7.0
    for i, (bid, _, _, title) in enumerate(imac_specs):
        x = M + i * (cw1 + gap)
        tiles.append(
            {
                "id": bid,
                "rect": [round(x), y1, round(cw1), h1],
                "radius": 34,
                "bg": "#FFFFFF",
                "layers": [fit_layer(bz_dir / f"{bid}.png", 24, 22, cw1 - 48, h1 - 112)],
                "label": {
                    "lines": [
                        {"text": f"iMac {title}", "px": 24, "weight": "semibold", "color": INK_DARK},
                        {"text": bid, "px": 19, "weight": "medium", "color": INK_MUTED},
                    ],
                    "leading": 1.24,
                    "pos": "bottom",
                    "inset": 24,
                    "inset_x": 16,
                },
            }
        )

    # Row 2: 4 MacBook Neo + 4 MacBook Air M5
    y2_sec = y1 + h1 + 24
    half_w = (W - 2 * M - 40) / 2.0
    tiles += section_label_tile("sec-neo", M, y2_sec, round(half_w), "MacBook Neo (4 Colorways)", "notchless")
    tiles += section_label_tile("sec-air", round(M + half_w + 40), y2_sec, round(half_w), 'MacBook Air 13" M5 (4 Colorways)', "notch")
    y2, h2 = y2_sec + 38, 372
    gap2 = 18
    cw2 = (half_w - 3 * gap2) / 4.0
    for i, (bid, _, _, title) in enumerate(neo_specs):
        x = M + i * (cw2 + gap2)
        tiles.append(
            {
                "id": bid,
                "rect": [round(x), y2, round(cw2), h2],
                "radius": 32,
                "bg": "#FFFFFF",
                "layers": [fit_layer(bz_dir / f"{bid}.png", 20, 22, cw2 - 40, h2 - 108)],
                "label": {
                    "lines": [
                        {"text": f"Neo {title}", "px": 23, "weight": "semibold", "color": INK_DARK},
                        {"text": bid, "px": 18, "weight": "medium", "color": INK_MUTED},
                    ],
                    "leading": 1.24,
                    "pos": "bottom",
                    "inset": 22,
                    "inset_x": 12,
                },
            }
        )
    for i, (bid, _, _, title) in enumerate(air_specs):
        x = M + half_w + 40 + i * (cw2 + gap2)
        tiles.append(
            {
                "id": bid,
                "rect": [round(x), y2, round(cw2), h2],
                "radius": 32,
                "bg": "#FFFFFF",
                "layers": [fit_layer(bz_dir / f"{bid}.png", 20, 22, cw2 - 40, h2 - 108)],
                "label": {
                    "lines": [
                        {"text": f"Air {title}", "px": 23, "weight": "semibold", "color": INK_DARK},
                        {"text": bid, "px": 18, "weight": "medium", "color": INK_MUTED},
                    ],
                    "leading": 1.24,
                    "pos": "bottom",
                    "inset": 22,
                    "inset_x": 12,
                },
            }
        )

    # Row 3: 2 MacBook Pro 16" ProLED + 2 Studio Display XDR
    y3_sec = y2 + h2 + 24
    tiles += section_label_tile("sec-pro", M, y3_sec, W - 2 * M, 'MacBook Pro 16" ProLED & Studio Display XDR', "proled / notchless")
    y3, h3, gap3 = y3_sec + 38, 504, 24
    cw3 = (W - 2 * M - 3 * gap3) / 4.0
    for i, (bid, _, _, title) in enumerate(pro_specs):
        x = M + i * (cw3 + gap3)
        is_dark = bid in ("mbp16-proled-black", "studio-xdr-dark")
        bg_spec = {"solid": "#111216", "studio_spotlight": {"color": "#3B82F6", "opacity": 0.16, "center": [0.5, 0.25]}} if is_dark else "#FFFFFF"
        tiles.append(
            {
                "id": bid,
                "rect": [round(x), y3, round(cw3), h3],
                "radius": 38,
                "bg": bg_spec,
                "layers": [fit_layer(bz_dir / f"{bid}.png", 36, 22, cw3 - 72, h3 - 118)],
                "label": {
                    "lines": [
                        {"text": title, "px": 25, "weight": "semibold", "color": INK_LIGHT if is_dark else INK_DARK},
                        {"text": bid, "px": 20, "weight": "medium", "color": INK_LIGHT_MUTED if is_dark else INK_MUTED},
                    ],
                    "leading": 1.25,
                    "pos": "bottom",
                    "inset": 24,
                    "inset_x": 20,
                },
            }
        )

    # Row 4 + Row 5: 9 iPads
    y4_sec = y3 + h3 + 24
    tiles += section_label_tile("sec-ipad", M, y4_sec, W - 2 * M, 'iPad Pro M5, iPad Air M4 & iPad A16 (9 Finishes & Orientations)', "landscape + portrait")
    y4, h4, gap4 = y4_sec + 38, 434, 22
    cw4 = (W - 2 * M - 4 * gap4) / 5.0
    for i, (bid, _, _, title) in enumerate(ipad_row1):
        x = M + i * (cw4 + gap4)
        tiles.append(
            {
                "id": bid,
                "rect": [round(x), y4, round(cw4), h4],
                "radius": 36,
                "bg": "#FFFFFF",
                "layers": [fit_layer(bz_dir / f"{bid}.png", 32, 22, cw4 - 64, h4 - 114)],
                "label": {
                    "lines": [
                        {"text": title, "px": 24, "weight": "semibold", "color": INK_DARK},
                        {"text": bid, "px": 19, "weight": "medium", "color": INK_MUTED},
                    ],
                    "leading": 1.24,
                    "pos": "bottom",
                    "inset": 24,
                    "inset_x": 16,
                },
            }
        )

    y5, h5, gap5 = y4 + h4 + 22, 434, 24
    cw5 = (W - 2 * M - 3 * gap5) / 4.0
    for i, (bid, _, _, title) in enumerate(ipad_row2):
        x = M + i * (cw5 + gap5)
        tiles.append(
            {
                "id": bid,
                "rect": [round(x), y5, round(cw5), h5],
                "radius": 36,
                "bg": "#FFFFFF",
                "layers": [fit_layer(bz_dir / f"{bid}.png", 36, 22, cw5 - 72, h5 - 114)],
                "label": {
                    "lines": [
                        {"text": title, "px": 24, "weight": "semibold", "color": INK_DARK},
                        {"text": bid, "px": 19, "weight": "medium", "color": INK_MUTED},
                    ],
                    "leading": 1.24,
                    "pos": "bottom",
                    "inset": 24,
                    "inset_x": 16,
                },
            }
        )

    compose_board(
        {"canvas": {"w": W, "h": H, "field": FIELD_HEX, "version": 3}, "radius": 36, "tiles": tiles},
        PREVIEWS_DIR / "preview-01-hardware-mac-ipad.png",
        "01",
    )


# ---------------------------------------------------------------------------
# BOARD 2: Hardware Gallery - iPhone (8), Foldable Duo (4), Studio Paired Duo (3)
# ---------------------------------------------------------------------------
def build_board_2(screens_dir):
    print("Building Preview 02: Hardware iPhone & Duo...")
    bz_dir = WORK_DIR / "bezels-02"
    bz_dir.mkdir(parents=True, exist_ok=True)

    iphones = [
        ("iphone-18-pro-black", str(screens_dir / "iphone_midnight.png"), "iPhone 18 Pro", "Black"),
        ("iphone-18-pro-silver", str(screens_dir / "iphone_silver.png"), "iPhone 18 Pro", "Silver"),
        ("iphone-18-pro-glacier", str(screens_dir / "iphone_sky.png"), "iPhone 18 Pro", "Glacier"),
        ("iphone-18-pro-burgundy", str(screens_dir / "iphone_pink.png"), "iPhone 18 Pro", "Burgundy"),
        ("iphone-17-pro-cosmic-orange", str(screens_dir / "iphone_orange.png"), "iPhone 17 Pro", "Cosmic Orange"),
        ("iphone-17-pro-deep-blue", str(screens_dir / "iphone_blue.png"), "iPhone 17 Pro", "Deep Blue"),
        ("iphone-17-sage", str(screens_dir / "iphone_green.png"), "iPhone 17", "Sage"),
        ("iphone-17-lavender", str(screens_dir / "iphone_purple.png"), "iPhone 17", "Lavender"),
    ]
    foldables = [
        ("iphone-duo-night-sky-open", str(screens_dir / "duo_night_open.png"), "notchless", "iPhone Duo Night Sky (Open)"),
        ("iphone-duo-star-white-open", str(screens_dir / "duo_star_open.png"), "notchless", "iPhone Duo Star White (Open)"),
        ("iphone-duo-night-sky-closed", str(screens_dir / "duo_night_closed.png"), "punch-camera", "iPhone Duo Night Sky (Closed)"),
        ("iphone-duo-star-white-closed", str(screens_dir / "duo_star_closed.png"), "punch-camera", "iPhone Duo Star White (Closed)"),
    ]
    paired_duos = [
        (
            "duo-side-by-side",
            "side-by-side",
            "iphone-18-pro-black",
            "iphone-18-pro-silver",
            str(screens_dir / "iphone_midnight.png"),
            str(screens_dir / "iphone_silver.png"),
            "side-by-side",
            "Black + Silver",
        ),
        (
            "duo-staggered",
            "staggered",
            "iphone-18-pro-burgundy",
            "iphone-18-pro-glacier",
            str(screens_dir / "iphone_pink.png"),
            str(screens_dir / "iphone_sky.png"),
            "staggered",
            "Burgundy + Glacier",
        ),
        (
            "duo-fan-pair",
            "fan-pair",
            "iphone-17-pro-cosmic-orange",
            "iphone-17-pro-deep-blue",
            str(screens_dir / "iphone_orange.png"),
            str(screens_dir / "iphone_blue.png"),
            "fan-pair",
            "Cosmic Orange + Deep Blue",
        ),
    ]

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = []
        for bid, scr, _, _ in iphones:
            futs.append(ex.submit(bezel_composite, Path(scr), bid, "dynamic-island", bz_dir / f"{bid}.png", 720, 14))
        for bid, scr, cut, _ in foldables:
            futs.append(ex.submit(bezel_composite, Path(scr), bid, cut, bz_dir / f"{bid}.png", 980, 16))
        for tid, lay, bl, br, sl, sr, _, _ in paired_duos:
            futs.append(ex.submit(bezel_composite_duo, Path(sl), Path(sr), bl, br, lay, bz_dir / f"{tid}.png", 1040, 18))
        for f in futs:
            f.result()

    W, H = 3600, 2100
    M = 48
    tiles = header_tiles(
        W,
        "BentoKit v4 Hardware Bezels: iPhone, Foldable Duo & Paired Studio Duos",
        "8 photorealistic iPhone colorways, 4 Apple Foldable iPhone Duo states, and 3 composite-duo layouts",
        "preview-02-hardware-iphone-duo.png",
    )

    # Top Section: 8 iPhones
    tiles += section_label_tile("sec-iph", M, 122, W - 2 * M, "iPhone 18 Pro & iPhone 17 (8 Colorways)", "cutout: dynamic-island")
    y1, h1, gap = 162, 854, 20
    cw1 = (W - 2 * M - 7 * gap) / 8.0
    for i, (bid, _, model, finish) in enumerate(iphones):
        x = M + i * (cw1 + gap)
        tiles.append(
            {
                "id": bid,
                "rect": [round(x), y1, round(cw1), h1],
                "radius": 36,
                "bg": "#FFFFFF",
                "layers": [fit_layer(bz_dir / f"{bid}.png", 28, 28, cw1 - 56, h1 - 140)],
                "label": {
                    "lines": [
                        {"text": f"{model} {finish}", "px": 22, "weight": "semibold", "color": INK_DARK},
                        {"text": bid, "px": 17, "weight": "medium", "color": INK_MUTED},
                    ],
                    "leading": 1.28,
                    "pos": "bottom",
                    "inset": 24,
                    "inset_x": 14,
                },
            }
        )

    # Bottom Section: Left 2x2 Foldable Duo + Right 3 Paired Studio Duos
    y2_sec = y1 + h1 + 28
    left_w = 1660
    right_x = M + left_w + 36
    right_w = W - M - right_x
    tiles += section_label_tile("sec-fold", M, y2_sec, left_w, "Apple Foldable iPhone Duo (4 States)", "open notchless / closed punch-camera")
    tiles += section_label_tile("sec-duo", right_x, y2_sec, right_w, "Paired Two-iPhone Studio Duos (bezel.py composite-duo)", "3 layouts")

    y2 = y2_sec + 38
    bot_h = H - y2 - 44
    fgap = 22
    fw = (left_w - fgap) / 2.0
    fh = (bot_h - fgap) / 2.0
    for idx, (bid, _, _, title) in enumerate(foldables):
        r, c = divmod(idx, 2)
        fx = M + c * (fw + fgap)
        fy = y2 + r * (fh + fgap)
        is_dark = "night-sky" in bid
        bg_spec = {"solid": "#101218", "studio_spotlight": {"color": "#60A5FA", "opacity": 0.16, "center": [0.5, 0.2]}} if is_dark else "#FFFFFF"
        tiles.append(
            {
                "id": bid,
                "rect": [round(fx), round(fy), round(fw), round(fh)],
                "radius": 36,
                "bg": bg_spec,
                "layers": [fit_layer(bz_dir / f"{bid}.png", 30, 20, fw - 60, fh - 112)],
                "label": {
                    "lines": [
                        {"text": title, "px": 23, "weight": "semibold", "color": INK_LIGHT if is_dark else INK_DARK},
                        {"text": bid, "px": 18, "weight": "medium", "color": INK_LIGHT_MUTED if is_dark else INK_MUTED},
                    ],
                    "leading": 1.24,
                    "pos": "bottom",
                    "inset": 20,
                    "inset_x": 18,
                },
            }
        )

    dgap = 22
    dw = (right_w - 2 * dgap) / 3.0
    for idx, (tid, lay, _, _, _, _, lay_name, pair_desc) in enumerate(paired_duos):
        dx = right_x + idx * (dw + dgap)
        bg_spec = (
            {"solid": "#0E1016", "radial_glow": {"colors": ["#F97316", "#2563EB"], "opacity": 0.22}}
            if idx == 2
            else {"solid": "#FFFFFF", "caustic_bands": {"color": "#2563EB", "accent_color": "#06B6D4", "opacity": 0.08}}
        )
        is_dark = idx == 2
        tiles.append(
            {
                "id": tid,
                "rect": [round(dx), round(y2), round(dw), round(bot_h)],
                "radius": 38,
                "bg": bg_spec,
                "layers": [fit_layer(bz_dir / f"{tid}.png", 26, 48, dw - 52, bot_h - 210)],
                "label": {
                    "lines": [
                        {"text": f"Layout: {lay_name}", "px": 27, "weight": "semibold", "color": INK_LIGHT if is_dark else INK_DARK},
                        {"text": pair_desc, "px": 21, "weight": "medium", "color": INK_LIGHT_MUTED if is_dark else INK_MUTED},
                    ],
                    "leading": 1.30,
                    "pos": "bottom",
                    "inset": 34,
                    "inset_x": 18,
                },
            }
        )

    compose_board(
        {"canvas": {"w": W, "h": H, "field": FIELD_HEX, "version": 3}, "radius": 36, "tiles": tiles},
        PREVIEWS_DIR / "preview-02-hardware-iphone-duo.png",
        "02",
    )


# ---------------------------------------------------------------------------
# BOARD 3: 16 Surface/Lighting/Depth Effects + 3D Tilt Presets + Keycaps + Glyphs
# ---------------------------------------------------------------------------
def build_board_3(screens_dir):
    print("Building Preview 03: Effects, 3D Tilts, Keycaps & Glyphs...")
    fx_dir = WORK_DIR / "fx-03"
    fx_dir.mkdir(parents=True, exist_ok=True)

    # Render 5 tilt3d presets + 2 keycaps (light/dark) + 1 glyph row + 2 backdrops for keycap tiles
    src_palette = CAROUSEL_ASSETS / "ui-groups.png"
    src_grading = screens_dir / "ember_grading.png"
    src_patch = X_ASSETS / "ui-payouts.png"

    # Pad full-bleed BentoKit icon with transparent margin for crisp drop shadows
    bentokit_icon_padded = fx_dir / "bentokit-icon-padded.png"
    if not bentokit_icon_padded.exists():
        with Image.open(BENTOKIT_ICON).convert("RGBA") as src_im:
            pad_px = 28
            padded = Image.new("RGBA", (src_im.width + 2 * pad_px, src_im.height + 2 * pad_px), (0, 0, 0, 0))
            padded.paste(src_im, (pad_px, pad_px), src_im)
            padded.save(bentokit_icon_padded)

    tilt_jobs = [
        ("tilt-float-slight", str(src_palette), ["--angle", "float-slight", "--width", "760", "--height", "416", "--radius", "28", "--sheen", "0.14", "--shadow", "0.22"]),
        ("tilt-hero-lift", str(src_grading), ["--angle", "hero-lift", "--width", "580", "--height", "558", "--radius", "28", "--sheen", "0.18", "--shadow", "0.22"]),
        ("tilt-cascade", f"{src_palette},{src_grading},{src_patch}", ["--angle", "cascade", "--width", "540", "--height", "360", "--radius", "24", "--sheen", "0.15", "--shadow", "0.22"]),
        ("tilt-duo-angle", f"{src_palette},{src_grading}", ["--angle", "duo-angle", "--width", "520", "--height", "440", "--radius", "24", "--sheen", "0.16", "--shadow", "0.22"]),
        ("tilt-specular-rim", str(src_grading), ["--angle", "hero-lift", "--width", "580", "--height", "558", "--radius", "28", "--sheen", "0.16", "--specular-rim", "0.90", "--shadow", "0.30"]),
    ]

    def run_tilt(name, inp, flags):
        out = fx_dir / f"{name}.png"
        if not out.exists():
            run([str(BIN_DIR / "tilt3d"), inp, str(out)] + flags)
        return out

    kc_light = fx_dir / "keycaps-light.png"
    kc_dark = fx_dir / "keycaps-dark.png"
    glyph_row = fx_dir / "glyph-row.png"
    wall_kc_light = fx_dir / "wall-kc-light.png"
    wall_kc_dark = fx_dir / "wall-kc-dark.png"

    W, H = 3600, 2400
    M = 48
    bot_tile_w = round((W - 2 * M - 2 * 24) / 3.0)
    bot_tile_h = 468

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(run_tilt, n, i, fl) for n, i, fl in tilt_jobs]
        if not kc_light.exists():
            futs.append(ex.submit(run, [str(BIN_DIR / "keycaps"), str(kc_light), "--keys", "⇧,⌘,P", "--size", "168", "--gap", "28", "--scheme", "light"]))
        if not kc_dark.exists():
            futs.append(ex.submit(run, [str(BIN_DIR / "keycaps"), str(kc_dark), "--keys", "⌃,⇧,4", "--size", "168", "--gap", "28", "--scheme", "dark"]))
        if not glyph_row.exists():
            futs.append(
                ex.submit(
                    run,
                    [
                        str(BIN_DIR / "glyph"),
                        str(glyph_row),
                        "--row",
                        "play.fill,bolt.fill,slider.horizontal.3,waveform,square.stack.3d.up.fill,cpu.fill,command",
                        "--height",
                        "116",
                        "--pitch",
                        "148",
                        "--stops",
                        "#1219ED,#3B82F6,#06B6D4,#10B981",
                        "--mode",
                        "glass",
                        "--scale",
                        "3",
                    ],
                )
            )
        if not wall_kc_light.exists():
            futs.append(ex.submit(run, [str(BIN_DIR / "backdrop"), str(wall_kc_light), str(bot_tile_w), str(bot_tile_h), "brand", "style=silk", "mood=light", "primary=#3B82F6", "secondary=#6366F1", "seed=2"]))
        if not wall_kc_dark.exists():
            futs.append(ex.submit(run, [str(BIN_DIR / "backdrop"), str(wall_kc_dark), str(bot_tile_w), str(bot_tile_h), "brand", "style=dusk-bloom", "mood=obsidian", "primary=#6366F1", "secondary=#0EA5E9", "seed=4"]))
        for f in futs:
            f.result()

    tiles = header_tiles(
        W,
        "BentoKit v4 Surface Effects, 3D Tilts & Calibrated Liquid Glass",
        "All 16 composable bin/compose effects, 5 bin/tilt3d presets, light/dark keycaps & SF Symbol glass row",
        "preview-03-effects-and-3d.png",
    )

    tiles += section_label_tile("sec-fx", M, 120, W - 2 * M, "16 Composable Apple-Grade Surface, Lighting & Depth Effects (bin/compose)", "analytic anti-aliased shaders")

    effects_specs = [
        ("rings", "rings", False, {"solid": "#FFFFFF", "rings": {"color": "#F97316", "count": 7, "spacing": 30, "width": 11, "opacity": 0.16, "center": [0.5, 0.42]}}, REDDIT_ASSETS / "reddit-app-icon.png"),
        ("dot_matrix", "dot_matrix", False, {"solid": "#FFFFFF", "dot_matrix": {"color": "#2563EB", "spacing": 22, "dot_radius": 2.6, "opacity": 0.22, "center": [0.5, 0.42], "falloff": 0.48}}, CAROUSEL_ASSETS / "fb-app-icon.png"),
        ("radial_ticks", "radial_ticks", False, {"solid": "#FFFFFF", "radial_ticks": {"color": "#10B981", "count": 60, "major_every": 5, "inner_r": 108, "outer_r": 168, "opacity": 0.28, "center": [0.5, 0.42]}}, REDDIT_ASSETS / "icon-upvotes.png"),
        ("caustic_bands", "caustic_bands", False, {"solid": "#FFFFFF", "caustic_bands": {"color": "#1219ED", "accent_color": "#06B6D4", "angle": -26, "bands": 3, "curve": 0.18, "opacity": 0.19}}, CAROUSEL_ASSETS / "icon-events.png"),
        ("sonic_arcs", "sonic_arcs", False, {"solid": "#FFFFFF", "sonic_arcs": {"color": "#2563EB", "count": 5, "spacing": 34, "width": 9, "opacity": 0.22, "start": 88, "spread": 44, "bilateral": True, "center": [0.5, 0.42]}}, X_ASSETS / "icon-bookmarks.png"),
        ("pulse_rings", "pulse_rings", True, {"solid": "#0C0E14", "pulse_rings": {"color": "#38BDF8", "count": 5, "spacing": 42, "width": 16, "opacity": 0.28, "start": 74, "glow": 0.30, "center": [0.5, 0.42]}}, X_ASSETS / "x-app-icon.png"),
        ("studio_spotlight", "studio_spotlight", True, {"solid": "#0C0D12", "studio_spotlight": {"color": "#FF9900", "accent_color": "#FBBF24", "center": [0.5, 0.20], "radius_x": 0.72, "radius_y": 0.56, "opacity": 0.34, "floor_bounce": 0.12}}, screens_dir / "ember_app_icon.png"),
        ("conic_prism", "conic_prism", False, {"solid": "#FFFFFF", "conic_prism": {"colors": ["#2563EB", "#06B6D4", "#8B5CF6", "#EC4899"], "center": [0.5, 0.42], "opacity": 0.22, "inner_r": 0.08, "falloff": 0.54}}, X_ASSETS / "icon-encrypted-dms.png"),
        ("contour_waves", "contour_waves", False, {"solid": "#FFFFFF", "contour_waves": {"color": "#10B981", "accent_color": "#0EA5E9", "lines": 8, "frequency": 3.0, "amplitude": 0.34, "width": 1.8, "opacity": 0.22, "angle": -14}}, REDDIT_ASSETS / "icon-saved.png"),
        ("grid_perspective", "grid_perspective", True, {"solid": "#0A0E1A", "grid_perspective": {"color": "#60A5FA", "spacing": 34, "line_width": 1.5, "opacity": 0.26, "horizon_y": 0.36, "fade": 0.55}}, screens_dir / "ember_tool_2.png"),
        ("glass_ribbons", "glass_ribbons", False, {"solid": "#FFFFFF", "glass_ribbons": {"color": "#4F46E5", "accent_color": "#06B6D4", "bands": 3, "angle": -22, "curve": 0.24, "sheen": 0.28, "opacity": 0.26}}, screens_dir / "ember_tool_4.png"),
        ("radial_glow", "radial_glow", True, {"solid": "#0A0C14", "radial_glow": {"colors": ["#3B82F6", "#8B5CF6", "#06B6D4"], "centers": [[0.46, 0.40], [0.64, 0.52], [0.32, 0.50]], "radii": [0.54, 0.46, 0.42], "opacity": 0.34}}, screens_dir / "ember_tool_1.png"),
        ("halftone_bloom", "halftone_bloom", False, {"solid": "#FFFFFF", "halftone_bloom": {"color": "#E11D48", "spacing": 19, "max_radius": 4.8, "min_radius": 0.8, "center": [0.5, 0.42], "falloff": 0.52, "opacity": 0.24, "inner_clear": 0.14}}, screens_dir / "ember_tool_3.png"),
        ("chromatic_mist", "chromatic_mist", False, {"solid": "#FFFFFF", "chromatic_mist": {"color": "#6366F1", "accent_color": "#38BDF8", "angle": 135, "softness": 0.68, "opacity": 0.28}}, CAROUSEL_ASSETS / "fb-app-icon.png"),
        ("specular_arc", "specular_arc", True, {"solid": "#0B0D14", "specular_arc": {"color": "#3B82F6", "accent_color": "#FFFFFF", "center": [0.5, 1.08], "radius": 0.84, "thickness": 0.14, "opacity": 0.32, "span": 1.3}}, bentokit_icon_padded),
        (
            "composable_stack",
            "Composable Stack",
            True,
            {
                "mesh": {"colors": ["#141935", "#0E2240", "#1E1338", "#0C0F1C"]},
                "dot_matrix": {"color": "#93C5FD", "spacing": 22, "dot_radius": 2.0, "opacity": 0.18, "center": [0.5, 0.42], "falloff": 0.55},
                "film_grain": {"strength": 0.016, "seed": 7},
                "vignette": {"strength": 0.28, "color": "#000000", "radius": 0.68},
            },
            screens_dir / "ember_grading.png",
        ),
    ]

    y_fx, gap_fx = 158, 20
    cw_fx = (W - 2 * M - 7 * gap_fx) / 8.0
    ch_fx = 484
    for idx, (tid, lbl, is_dark, bg_obj, icon_path) in enumerate(effects_specs):
        r, c = divmod(idx, 8)
        x = M + c * (cw_fx + gap_fx)
        y = y_fx + r * (ch_fx + gap_fx)
        if tid == "composable_stack":
            dual_shadow = {
                "x": 0,
                "y": 18,
                "blur": 36,
                "alpha": 0.42,
                "color": "#38BDF8",
                "contact": {"x": 0, "y": 5, "blur": 10, "alpha": 0.55, "color": "#000000"},
            }
            lyr = fit_layer(icon_path, 52, 54, cw_fx - 104, ch_fx - 180, shadow=dual_shadow, radius=24, allow_edge_bleed=True)
            label_obj = {
                "lines": [
                    {"text": "Composable Stack", "px": 22, "weight": "semibold", "color": INK_LIGHT},
                    {"text": "mesh + dots + grain + contact", "px": 16, "weight": "medium", "color": INK_LIGHT_MUTED},
                ],
                "leading": 1.24,
                "pos": "bottom",
                "inset": 24,
                "inset_x": 12,
            }
        else:
            icon_box = 186
            sh = {"y": 12, "blur": 26, "alpha": 0.30} if is_dark else {"y": 10, "blur": 22, "alpha": 0.14}
            lyr = fit_layer(icon_path, (cw_fx - icon_box) / 2, 108, icon_box, icon_box, shadow=sh)
            label_obj = {
                "text": lbl,
                "px": 23,
                "weight": "semibold",
                "color": INK_LIGHT if is_dark else INK_DARK,
                "pos": "bottom",
                "inset": 30,
                "inset_x": 14,
            }
        tiles.append(
            {
                "id": f"fx-{tid}",
                "rect": [round(x), round(y), round(cw_fx), ch_fx],
                "radius": 34,
                "bg": bg_obj,
                "layers": [lyr],
                "label": label_obj,
            }
        )

    # Bottom Section A: 5 tilt3d presets
    y_t3_sec = y_fx + 2 * ch_fx + gap_fx + 26
    tiles += section_label_tile("sec-t3", M, y_t3_sec, W - 2 * M, "New 3D Perspective Presets (bin/tilt3d)", "Core Animation CATransform3D + Metal")
    y_t3, h_t3, gap_t3 = y_t3_sec + 38, 520, 22
    cw_t3 = (W - 2 * M - 4 * gap_t3) / 5.0
    t3_meta = [
        ("tilt-float-slight", "float-slight", "Subtle editorial hover", False),
        ("tilt-hero-lift", "hero-lift", "Elevated keynote card", False),
        ("tilt-cascade", "cascade", "3-card depth cascade", False),
        ("tilt-duo-angle", "duo-angle", "Paired opposing 3D angle", False),
        ("tilt-specular-rim", "--specular-rim 0.90", "Top-leading optical rim", True),
    ]
    for i, (fname, title, sub, is_dark) in enumerate(t3_meta):
        x = M + i * (cw_t3 + gap_t3)
        bg_s = {"solid": "#0D1018", "studio_spotlight": {"color": "#3B82F6", "opacity": 0.22, "center": [0.5, 0.2]}} if is_dark else "#FFFFFF"
        tiles.append(
            {
                "id": fname,
                "rect": [round(x), y_t3, round(cw_t3), h_t3],
                "radius": 36,
                "bg": bg_s,
                "layers": [fit_layer(fx_dir / f"{fname}.png", 26, 20, cw_t3 - 52, h_t3 - 122)],
                "label": {
                    "lines": [
                        {"text": f"tilt3d: {title}", "px": 24, "weight": "semibold", "color": INK_LIGHT if is_dark else INK_DARK},
                        {"text": sub, "px": 19, "weight": "medium", "color": INK_LIGHT_MUTED if is_dark else INK_MUTED},
                    ],
                    "leading": 1.24,
                    "pos": "bottom",
                    "inset": 24,
                    "inset_x": 16,
                },
            }
        )

    # Bottom Section B: Keycaps (Light & Dark) + SF Symbol Glass Row
    y_b_sec = y_t3 + h_t3 + 26
    tiles += section_label_tile("sec-kc", M, y_b_sec, W - 2 * M, "Calibrated Liquid Glass Keycaps & SF Symbol Row (bin/keycaps + bin/glyph)", "Real SwiftUI .glassEffect")
    y_b = y_b_sec + 38
    gap_b = 24
    # 1. Light Keycaps
    tiles.append(
        {
            "id": "kc-light",
            "rect": [M, y_b, bot_tile_w, bot_tile_h],
            "radius": 38,
            "bg": {"image": str(wall_kc_light), "crop": [0, 0, bot_tile_w, bot_tile_h]},
            "layers": [fit_layer(kc_light, 80, 66, bot_tile_w - 160, bot_tile_h - 190, shadow={"y": 14, "blur": 28, "alpha": 0.16})],
            "label": {
                "lines": [
                    {"text": "Liquid Glass Keycaps (Light Mode)", "px": 27, "weight": "semibold", "color": INK_DARK},
                    {"text": 'bin/keycaps --keys "⇧,⌘,P" --scheme light', "px": 20, "weight": "semibold", "color": "#1D1D1FC8"},
                ],
                "leading": 1.26,
                "pos": "bottom",
                "inset": 28,
            },
        }
    )
    # 2. Dark Keycaps
    tiles.append(
        {
            "id": "kc-dark",
            "rect": [M + bot_tile_w + gap_b, y_b, bot_tile_w, bot_tile_h],
            "radius": 38,
            "bg": {"image": str(wall_kc_dark), "crop": [0, 0, bot_tile_w, bot_tile_h]},
            "layers": [fit_layer(kc_dark, 80, 66, bot_tile_w - 160, bot_tile_h - 190, shadow={"y": 16, "blur": 32, "alpha": 0.34})],
            "label": {
                "lines": [
                    {"text": "Liquid Glass Keycaps (Dark Mode)", "px": 27, "weight": "semibold", "color": INK_LIGHT},
                    {"text": 'bin/keycaps --keys "⌃,⇧,4" --scheme dark', "px": 20, "weight": "medium", "color": INK_LIGHT_MUTED},
                ],
                "leading": 1.26,
                "pos": "bottom",
                "inset": 28,
            },
        }
    )
    # 3. Glyph Row
    tiles.append(
        {
            "id": "glyph-row-card",
            "rect": [M + 2 * (bot_tile_w + gap_b), y_b, bot_tile_w, bot_tile_h],
            "radius": 38,
            "bg": {"solid": "#FFFFFF", "caustic_bands": {"color": "#1219ED", "accent_color": "#06B6D4", "angle": -22, "bands": 3, "opacity": 0.12}},
            "layers": [fit_layer(glyph_row, 48, 86, bot_tile_w - 96, bot_tile_h - 210)],
            "label": {
                "lines": [
                    {"text": "Liquid Glass SF Symbol Row", "px": 27, "weight": "semibold", "color": INK_DARK},
                    {"text": "bin/glyph --row ... --mode glass (7 symbols)", "px": 20, "weight": "medium", "color": INK_MUTED},
                ],
                "leading": 1.26,
                "pos": "bottom",
                "inset": 28,
            },
        }
    )

    compose_board(
        {"canvas": {"w": W, "h": H, "field": FIELD_HEX, "version": 3}, "radius": 36, "tiles": tiles},
        PREVIEWS_DIR / "preview-03-effects-and-3d.png",
        "03",
    )


# ---------------------------------------------------------------------------
# BOARD 4: Card Layout Variations (genuinely built via tools/kinds.py!)
# ---------------------------------------------------------------------------
def build_board_4(screens_dir):
    print("Building Preview 04: Card Layout Variations (tools/kinds.py)...")
    lay_dir = WORK_DIR / "layouts-04"
    lay_dir.mkdir(parents=True, exist_ok=True)

    # Prepare crisp hardware & 3D peek assets for render-pair and render-peek tiles
    iph_a = bezel_composite(screens_dir / "iphone_midnight.png", "iphone-18-pro-black", "dynamic-island", lay_dir / "iph-black.png", 640, 14)
    iph_b = bezel_composite(screens_dir / "iphone_silver.png", "iphone-18-pro-silver", "dynamic-island", lay_dir / "iph-silver.png", 640, 14)
    mbp_peek = bezel_composite(screens_dir / "macbook_orange.png", "mbp16-proled-black", "proled", lay_dir / "mbp-peek.png", 1200, 16)
    peek_3d_path = lay_dir / "peek-inspector-3d.png"
    if not peek_3d_path.exists():
        run(
            [
                str(BIN_DIR / "tilt3d"),
                str(screens_dir / "peek_inspector_raw.png"),
                str(peek_3d_path),
                "--angle",
                "left",
                "--width",
                "860",
                "--height",
                "680",
                "--radius",
                "34",
                "--sheen",
                "0.16",
                "--shadow",
                "0.22",
            ]
        )

    W, H = 3600, 2200
    M = 48
    G = 24
    brand_fb = {
        "colors": {
            "primary": "#0866FF",
            "secondary": "#4998FF",
            "accent_gradient": ["#0044C4", "#0866FF", "#4998FF"],
            "surface_light": "#FFFFFF",
            "surface_dark": "#18191A",
            "ink_light": INK_DARK,
            "ink_dark": INK_LIGHT,
        }
    }
    brand_ember = {
        "colors": {
            "primary": "#FF9900",
            "secondary": "#EA580C",
            "accent_gradient": ["#EA580C", "#FF9900", "#FBBF24"],
            "surface_light": "#FFFFFF",
            "surface_dark": "#0E0D0C",
            "ink_light": INK_DARK,
            "ink_dark": INK_LIGHT,
        }
    }
    brand_reddit = {
        "colors": {
            "primary": "#FF4500",
            "secondary": "#FF7833",
            "accent_gradient": ["#D93200", "#FF4500", "#FF7833"],
            "surface_light": "#FFFFFF",
            "surface_dark": "#0B1416",
            "ink_light": INK_DARK,
            "ink_dark": INK_LIGHT,
        }
    }

    s_scale = W / 3840.0
    label_px = 34
    label_inset = 32
    label_band = label_inset + label_px * 0.705 + 22
    ctx = {
        "s": s_scale,
        "label_px": label_px,
        "label_inset": label_inset,
        "cap": label_px * 0.705,
        "band": label_band,
        "floor": 14,
        "W": W,
    }

    def make_kinds_tile(slot_id, rect, entry, brand=brand_fb):
        slot = {"id": slot_id, "rect": rect, "kinds": [entry["kind"]]}
        t = bento_kinds.build_tile(slot, entry, ctx, str(REPO_ROOT), str(lay_dir), brand=brand)
        t["radius"] = 38
        # Ensure label uses exact board label_px cleanly
        if "label" in t and isinstance(t["label"], dict):
            t["label"].setdefault("px", label_px)
            t["label"].setdefault("weight", "semibold")
            t["label"].setdefault("inset", label_inset)
        return t

    tiles = header_tiles(
        W,
        "BentoKit v4 Card Layout Grammar (tools/kinds.py)",
        "Every tile below is placed live through tools/kinds.py build_tile() and composed by bin/compose",
        "preview-04-card-layouts.png",
    )

    # Row 1 (y=138, h=632): icon-grid 2x2, icon-grid 3x2, render-stack, spotlight-crop
    y1, h1 = 138, 632
    w_ig2, w_ig3, w_stk, w_spot = 620, 820, 960, W - 2 * M - (620 + 820 + 960 + 3 * G)
    x_ig2 = M
    x_ig3 = x_ig2 + w_ig2 + G
    x_stk = x_ig3 + w_ig3 + G
    x_spot = x_stk + w_stk + G

    tiles.append(
        make_kinds_tile(
            "ig-2x2",
            [x_ig2, y1, w_ig2, h1],
            {
                "id": "ig-2x2",
                "kind": "icon-grid",
                "cols": 2,
                "icon_gap": 28,
                "label": "icon-grid (2x2)",
                "sources": [
                    str(screens_dir / "ember_tool_1.png"),
                    str(screens_dir / "ember_tool_2.png"),
                    str(screens_dir / "ember_tool_3.png"),
                    str(screens_dir / "ember_tool_4.png"),
                ],
                "bg": {"solid": "#FFFFFF", "dot_matrix": {"color": "#EA580C", "opacity": 0.12, "spacing": 24}},
            },
            brand=brand_ember,
        )
    )
    tiles.append(
        make_kinds_tile(
            "ig-3x2",
            [x_ig3, y1, w_ig3, h1],
            {
                "id": "ig-3x2",
                "kind": "icon-grid",
                "cols": 3,
                "icon_gap": 24,
                "label": "icon-grid (3x2)",
                "sources": [
                    str(CAROUSEL_ASSETS / "fb-app-icon.png"),
                    str(CAROUSEL_ASSETS / "icon-events.png"),
                    str(X_ASSETS / "x-app-icon.png"),
                    str(X_ASSETS / "icon-bookmarks.png"),
                    str(REDDIT_ASSETS / "reddit-app-icon.png"),
                    str(REDDIT_ASSETS / "icon-upvotes.png"),
                ],
                "bg": {"solid": "#FFFFFF", "caustic_bands": {"color": "#2563EB", "accent_color": "#06B6D4", "opacity": 0.10}},
            },
        )
    )
    tiles.append(
        make_kinds_tile(
            "render-stack",
            [x_stk, y1, w_stk, h1],
            {
                "id": "render-stack",
                "kind": "render-stack",
                "stack_dir": "up-right",
                "stack_dx": 74,
                "stack_dy": -56,
                "stack_scale_step": 0.06,
                "label": "render-stack (up-right cascade)",
                "sources": [
                    str(screens_dir / "stack_card_1.png"),
                    str(screens_dir / "stack_card_2.png"),
                    str(screens_dir / "stack_card_3.png"),
                ],
                "bg": {"solid": "#FFFFFF", "dot_matrix": {"color": "#1219ED", "opacity": 0.14, "spacing": 26}},
            },
        )
    )
    spot_tile = make_kinds_tile(
        "spotlight-crop",
        [x_spot, y1, w_spot, h1],
        {
            "id": "spotlight-crop",
            "kind": "spotlight-crop",
            "peek": "bottom",
            "focus": [0.36, 0.50],
            "zoom": 0.72,
            "scrim": True,
            "label": "spotlight-crop + scrim",
            "bg": "#0C0B0A",
            "sources": [str(screens_dir / "macbook_orange.png")],
        },
        brand=brand_ember,
    )
    for lyr in spot_tile.get("layers", []):
        lyr["allow_edge_bleed"] = True
        lyr["radius"] = 24
    tiles.append(spot_tile)

    # Row 2 (y=794, h=656): render-pair (side-by-side), render-pair (staggered), render-peek (bottom-right), render-peek (top-right)
    y2, h2 = y1 + h1 + G, 656
    w_p1, w_p2, w_pk1 = 910, 910, 810
    w_pk2 = W - 2 * M - (w_p1 + w_p2 + w_pk1 + 3 * G)
    x_p1 = M
    x_p2 = x_p1 + w_p1 + G
    x_pk1 = x_p2 + w_p2 + G
    x_pk2 = x_pk1 + w_pk1 + G

    tiles.append(
        make_kinds_tile(
            "pair-side",
            [x_p1, y2, w_p1, h2],
            {
                "id": "pair-side",
                "kind": "render-pair",
                "pair_layout": "side-by-side",
                "pair_gap": 34,
                "label": "render-pair (side-by-side)",
                "bg": {"solid": "#0E1018", "studio_spotlight": {"color": "#3B82F6", "opacity": 0.24, "center": [0.5, 0.2]}},
                "sources": [str(iph_a), str(iph_b)],
            },
        )
    )
    tiles.append(
        make_kinds_tile(
            "pair-stag",
            [x_p2, y2, w_p2, h2],
            {
                "id": "pair-stag",
                "kind": "render-pair",
                "pair_layout": "staggered",
                "pair_gap": 28,
                "label": "render-pair (staggered)",
                "bg": {"solid": "#FFFFFF", "chromatic_mist": {"color": "#0866FF", "accent_color": "#4998FF", "opacity": 0.14}},
                "sources": [str(CAROUSEL_ASSETS / "card-page-1.png"), str(CAROUSEL_ASSETS / "card-insights-2.png")],
            },
            brand=brand_fb,
        )
    )
    tiles.append(
        make_kinds_tile(
            "peek-br",
            [x_pk1, y2, w_pk1, h2],
            {
                "id": "peek-br",
                "kind": "render-peek",
                "peek": "bottom-right",
                "peek_cut_x": 140,
                "peek_cut_y": 54,
                "peek_width_frac": 1.05,
                "peek_height_frac": 1.02,
                "label": "render-peek (bottom-right)",
                "bg": "#FFFFFF",
                "sources": [str(mbp_peek)],
            },
        )
    )
    tiles.append(
        make_kinds_tile(
            "peek-tr",
            [x_pk2, y2, w_pk2, h2],
            {
                "id": "peek-tr",
                "kind": "render-peek",
                "peek": "top-right",
                "peek_cut_x": 195,
                "peek_cut_y": 165,
                "peek_width_frac": 1.24,
                "peek_height_frac": 1.24,
                "label": "render-peek (top-right 3D)",
                "bg": {"solid": "#FFFFFF", "glass_ribbons": {"color": "#2563EB", "accent_color": "#06B6D4", "opacity": 0.10}},
                "sources": [str(peek_3d_path)],
            },
        )
    )

    # Row 3 (y=1474, h=678):
    # Left stack (w=1220): render-beside (h=327) + pill-wall (h=327)
    # Middle tall (w=660, h=678): staggered-pills (3-row R->L->R)
    # Right version-lockup symmetry showcase (w=1576, h=678):
    #   Left sub-stack (w=944): version-lockup short light (h=327) + version-lockup short dark (h=327)
    #   Right tall (w=608, h=678): version-lockup tall vertical (0.0 px vertical symmetry fix)
    y3 = y2 + h2 + G
    h3 = H - y3 - 44
    h3_half = (h3 - G) // 2

    w_left_col = 1220
    w_stag_col = 660
    x_stag = M + w_left_col + G
    x_vl_short = x_stag + w_stag_col + G
    w_vl_short = 936
    x_vl_tall = x_vl_short + w_vl_short + G
    w_vl_tall = W - M - x_vl_tall

    tiles.append(
        make_kinds_tile(
            "render-beside",
            [M, y3, w_left_col, h3_half],
            {
                "id": "render-beside",
                "kind": "render-beside",
                "visual_side": "right",
                "peek_edge": True,
                "peek_bleed": 0.14,
                "visual_frac": 0.56,
                "label": "render-beside (peek edge)",
                "bg": {"solid": "#FFFFFF", "radial_ticks": {"color": "#FF4500", "opacity": 0.10, "inner_r": 120, "outer_r": 210}},
                "sources": [str(REDDIT_ASSETS / "ui-search.png")],
            },
        )
    )
    tiles.append(
        make_kinds_tile(
            "pill-wall",
            [M, y3 + h3_half + G, w_left_col, h3 - h3_half - G],
            {
                "id": "pill-wall",
                "kind": "pill-wall",
                "rows": 2,
                "row_gap": 18,
                "pill_gap": 18,
                "peek_bleed": 0.16,
                "label": "pill-wall (2-row edge bleed)",
                "bg": "#FFFFFF",
                "sources": [
                    str(REDDIT_ASSETS / "ui-search.png"),
                    str(CAROUSEL_ASSETS / "ui-memories.png"),
                    str(CAROUSEL_ASSETS / "ui-messenger.png"),
                    str(X_ASSETS / "ui-trends.png"),
                ],
            },
        )
    )
    tiles.append(
        make_kinds_tile(
            "staggered-pills",
            [x_stag, y3, w_stag_col, h3],
            {
                "id": "staggered-pills",
                "kind": "staggered-pills",
                "pill_gap": 28,
                "peek_bleed": 0.15,
                "label": "staggered-pills (R-L-R)",
                "bg": "#FFFFFF",
                "sources": [
                    str(X_ASSETS / "ui-pill-1.png"),
                    str(X_ASSETS / "ui-pill-2.png"),
                    str(X_ASSETS / "ui-pill-3.png"),
                ],
            },
        )
    )
    tiles.append(
        make_kinds_tile(
            "vl-short-light",
            [x_vl_short, y3, w_vl_short, h3_half],
            {
                "id": "vl-short-light",
                "kind": "version-lockup",
                "label": "Facebook 2026",
                "sublabel": "version-lockup (short horizontal)",
                "bg": "#FFFFFF",
                "sources": [str(CAROUSEL_ASSETS / "fb-app-icon.png")],
            },
            brand=brand_fb,
        )
    )
    tiles.append(
        make_kinds_tile(
            "vl-short-dark",
            [x_vl_short, y3 + h3_half + G, w_vl_short, h3 - h3_half - G],
            {
                "id": "vl-short-dark",
                "kind": "version-lockup",
                "label": "Ember 4.0",
                "sublabel": "version-lockup (dark surface)",
                "bg": {"solid": "#0E0D0C", "studio_spotlight": {"color": "#FF9900", "opacity": 0.18, "center": [0.24, 0.5]}},
                "sources": [str(screens_dir / "ember_app_icon.png")],
            },
            brand=brand_ember,
        )
    )
    tiles.append(
        make_kinds_tile(
            "vl-tall",
            [x_vl_tall, y3, w_vl_tall, h3],
            {
                "id": "vl-tall",
                "kind": "version-lockup",
                "label": "reddit 2026",
                "sublabel": "0.0 px vertical symmetry",
                "bg": "#FFFFFF",
                "sources": [str(REDDIT_ASSETS / "reddit-app-icon.png")],
            },
            brand=brand_reddit,
        )
    )

    compose_board(
        {
            "canvas": {"w": W, "h": H, "field": FIELD_HEX, "version": 3},
            "radius": 38,
            "defaults": {"label_px": label_px, "label_inset": label_inset, "label_weight": "semibold"},
            "tiles": tiles,
        },
        PREVIEWS_DIR / "preview-04-card-layouts.png",
        "04",
    )


# ---------------------------------------------------------------------------
# BOARD 5: 8 Wallpaper Geometries x 5 Brands + 4 Moods + 4 Liquid Glass Heroes + 400% Proofs
# ---------------------------------------------------------------------------
def build_board_5():
    print("Building Preview 05: Brand Wallpapers & Calibrated Liquid Glass...")
    w_dir = WORK_DIR / "walls-05"
    w_dir.mkdir(parents=True, exist_ok=True)

    W, H = 3600, 2500
    M = 48

    styles = ["aurora", "sheets", "silk", "prism", "studio-horizon", "mesh-flow", "glass-folds", "dusk-bloom"]
    brands = [
        ("amber", "Obsidian Amber", "#FF9900", "#EA580C", "obsidian"),
        ("clearsky", "Clear Sky Blue", "#1219ED", "#4F46E5", "vivid"),
        ("emerald", "Botanical Emerald", "#10B981", "#059669", "deep"),
        ("rose", "Editorial Rose", "#E11D48", "#FB7185", "vivid"),
        ("slate", "Titanium Slate", "#475569", "#94A3B8", "light"),
    ]
    moods = [
        ("vivid", "mood=vivid", "Vibrant full-chroma hero"),
        ("light", "mood=light", "Airy pastel daylight studio"),
        ("deep", "mood=deep", "Rich saturated editorial tone"),
        ("obsidian", "mood=obsidian", "Luminous dark flagship depth"),
    ]

    label_col_w = 328
    cell_gap_x = 16
    cell_gap_y = 14
    cell_w = round((W - 2 * M - label_col_w - 8 * cell_gap_x) / 8.0)
    cell_h = 216

    mood_gap = 20
    mood_w = round((W - 2 * M - 3 * mood_gap) / 4.0)
    mood_h = 186

    hero_gap = 20
    hero_w = round((W - 2 * M - 3 * hero_gap) / 4.0)
    hero_h = 414
    proof_h = 310

    heroes = [
        ("hero-aurora", "Aurora", "glass-milky", "#1219ED", "#4F46E5", "aurora", "vivid", "aurora / vivid (glass-milky)"),
        ("hero-ember", "Ember", "glass-obsidian", "#FF9900", "#EA580C", "dusk-bloom", "obsidian", "dusk-bloom / obsidian (glass-obsidian)"),
        ("hero-emerald", "Emerald", "glass-milky", "#10B981", "#059669", "silk", "vivid", "silk / vivid (glass-milky)"),
        ("hero-obsidian", "Obsidian", "glass-obsidian", "#6366F1", "#0EA5E9", "glass-folds", "obsidian", "glass-folds / obsidian (glass-obsidian)"),
    ]

    # Parallelize all 40 matrix walls + 4 mood walls + 4 heroes
    def gen_wall(out_path, w, h, st, mood, p, s, seed):
        if not out_path.exists():
            run(
                [
                    str(BIN_DIR / "backdrop"),
                    str(out_path),
                    str(w),
                    str(h),
                    "brand",
                    f"style={st}",
                    f"mood={mood}",
                    f"primary={p}",
                    f"secondary={s}",
                    f"seed={seed}",
                ]
            )
        return out_path

    def gen_hero(hid, word, recipe, p, s, st, mood):
        out_path = w_dir / f"{hid}.png"
        if not out_path.exists():
            run(
                [
                    "bash",
                    str(TOOLS_DIR / "hero.sh"),
                    str(out_path),
                    str(hero_w),
                    str(hero_h),
                    word,
                    recipe,
                    "--primary",
                    p,
                    "--secondary",
                    s,
                    "--style",
                    st,
                    "--mood",
                    mood,
                    "--seed",
                    "2",
                ]
            )
        return out_path

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        futs = []
        for r_idx, (bkey, _, p, s, mood) in enumerate(brands):
            for c_idx, st in enumerate(styles):
                out_p = w_dir / f"mat-{bkey}-{st}.png"
                futs.append(ex.submit(gen_wall, out_p, cell_w, cell_h, st, mood, p, s, r_idx + c_idx + 1))
        for m_idx, (mkey, _, _) in enumerate(moods):
            out_m = w_dir / f"mood-{mkey}.png"
            futs.append(ex.submit(gen_wall, out_m, mood_w, mood_h, "glass-folds", mkey, "#1219ED", "#4F46E5", 3))
        for hid, word, recipe, p, s, st, mood, _ in heroes:
            futs.append(ex.submit(gen_hero, hid, word, recipe, p, s, st, mood))
        for f in futs:
            f.result()

    tiles = header_tiles(
        W,
        "BentoKit v4 OKLCH Brand Wallpapers & Calibrated Liquid Glass",
        "8 procedural geometries x 5 brand aesthetics, 4 mood ramps, 4 SwiftUI .glassEffect heroes & 400% rim-refraction proofs",
        "preview-05-brand-wallpapers-and-glass.png",
    )

    # Column headers for 8 geometries
    y_col_hdr = 114
    x_mat0 = M + label_col_w + cell_gap_x
    for c_idx, st in enumerate(styles):
        cx = x_mat0 + c_idx * (cell_w + cell_gap_x)
        tiles.append(
            {
                "id": f"col-{st}",
                "kind": "wall",
                "rect": [round(cx), y_col_hdr, cell_w, 28],
                "label": {"text": st, "px": 21, "weight": "semibold", "color": INK_DARK, "pos": "center"},
            }
        )

    # 5x8 Matrix
    y_mat0 = 148
    for r_idx, (bkey, bname, p, s, mood) in enumerate(brands):
        ry = y_mat0 + r_idx * (cell_h + cell_gap_y)
        # Left Brand Identity Card
        is_light_brand = mood == "light"
        tiles.append(
            {
                "id": f"brand-lbl-{bkey}",
                "rect": [M, ry, label_col_w, cell_h],
                "radius": 28,
                "bg": {"linear": {"stops": [p, s], "angle": 135}},
                "label": {
                    "lines": [
                        {"text": bname, "px": 25, "weight": "bold", "color": INK_LIGHT},
                        {"text": f"{p}  /  {s}", "px": 18, "weight": "medium", "color": "#FFFFFFD8"},
                        {"text": f"mood={mood}", "px": 18, "weight": "semibold", "color": "#FFFFFFC0"},
                    ],
                    "leading": 1.32,
                    "align": "left",
                    "pos": "center",
                    "inset_x": 24,
                },
            }
        )
        for c_idx, st in enumerate(styles):
            cx = x_mat0 + c_idx * (cell_w + cell_gap_x)
            tiles.append(
                {
                    "id": f"mat-{bkey}-{st}",
                    "rect": [round(cx), ry, cell_w, cell_h],
                    "radius": 26,
                    "bg": {"image": str(w_dir / f"mat-{bkey}-{st}.png"), "crop": [0, 0, cell_w, cell_h]},
                }
            )

    # 4-Mood Comparison Strip
    y_m_sec = y_mat0 + 5 * cell_h + 4 * cell_gap_y + 22
    tiles += section_label_tile("sec-moods", M, y_m_sec, W - 2 * M, "4 OKLCH Mood Ramps (glass-folds on Clear Sky #1219ED)", "vivid / light / deep / obsidian")
    y_m = y_m_sec + 36
    for m_idx, (mkey, mlbl, mdesc) in enumerate(moods):
        mx = M + m_idx * (mood_w + mood_gap)
        is_light_m = mkey == "light"
        tiles.append(
            {
                "id": f"mood-card-{mkey}",
                "rect": [round(mx), y_m, mood_w, mood_h],
                "radius": 30,
                "bg": {"image": str(w_dir / f"mood-{mkey}.png"), "crop": [0, 0, mood_w, mood_h]},
                "label": {
                    "lines": [
                        {"text": mlbl, "px": 27, "weight": "bold", "color": INK_DARK if is_light_m else INK_LIGHT},
                        {"text": mdesc, "px": 20, "weight": "medium", "color": INK_MUTED if is_light_m else "#FFFFFFD0"},
                    ],
                    "leading": 1.28,
                    "align": "left",
                    "pos": "bottom",
                    "inset": 24,
                    "inset_x": 28,
                },
            }
        )

    # Bottom Showcase: 4 Calibrated Liquid Glass Heroes + 400% Rim-Refraction Proof Strip
    y_h_sec = y_m + mood_h + 24
    tiles += section_label_tile(
        "sec-heroes",
        M,
        y_h_sec,
        W - 2 * M,
        "Calibrated Apple Liquid Glass Heroes (tools/hero.sh) + 400% Rim-Refraction Proofs (No Glass | Real .glassEffect)",
        "Zero muddy gray, crisp bevel specular contrast",
    )
    y_hero = y_h_sec + 36
    y_proof = y_hero + hero_h + 16
    for idx, (hid, word, recipe, p, s, st, mood, meta_desc) in enumerate(heroes):
        hx = M + idx * (hero_w + hero_gap)
        # Hero Tile
        tiles.append(
            {
                "id": hid,
                "rect": [round(hx), y_hero, hero_w, hero_h],
                "radius": 36,
                "bg": {"image": str(w_dir / f"{hid}.png"), "crop": [0, 0, hero_w, hero_h]},
                "label": {
                    "text": meta_desc,
                    "px": 19,
                    "weight": "semibold",
                    "color": "#FFFFFFDD",
                    "pos": "bottom",
                    "inset": 18,
                },
            }
        )
        # 400% Rim-Refraction Proof Tile directly underneath
        proof_img = w_dir / f"{hid}-proof.png"
        tiles.append(
            {
                "id": f"{hid}-proof",
                "rect": [round(hx), y_proof, hero_w, proof_h],
                "radius": 28,
                "bg": "#FFFFFF",
                "layers": [fit_layer(proof_img, 24, 18, hero_w - 48, proof_h - 86, radius=18, allow_edge_bleed=True)],
                "label": {
                    "lines": [
                        {"text": f"400% Optical Rim Proof: {word}", "px": 20, "weight": "semibold", "color": INK_DARK},
                        {"text": "Left: No Glass  |  Right: Real SwiftUI .glassEffect", "px": 17, "weight": "medium", "color": INK_MUTED},
                    ],
                    "leading": 1.24,
                    "pos": "bottom",
                    "inset": 16,
                    "inset_x": 16,
                },
            }
        )

    compose_board(
        {"canvas": {"w": W, "h": H, "field": FIELD_HEX, "version": 3}, "radius": 34, "tiles": tiles},
        PREVIEWS_DIR / "preview-05-brand-wallpapers-and-glass.png",
        "05",
    )


# ---------------------------------------------------------------------------
# BOARD 6: Live Brand Ingestion & Autonomous Style Curation (3 real targets)
# ---------------------------------------------------------------------------
def build_board_6(screens_dir):
    print("Building Preview 06: Live Brand Ingestion & Autonomous Style Curation...")
    ing_root = WORK_DIR / "ingest-06"
    ing_root.mkdir(parents=True, exist_ok=True)

    targets = [
        {
            "key": "reddit",
            "title": "Reddit Brand Package",
            "src_badge": "--package examples/reddit",
            "ingest_args": ["--package", str(REPO_ROOT / "examples" / "reddit")],
            "hw_slot": "imac",
            "screen": screens_dir / "desktop_orange.png",
            "cutout": "notchless",
            "hero_word": "reddit",
            "hero_recipe_override": "glass-milky",
            "hero_mood_override": "vivid",
        },
        {
            "key": "x",
            "title": "X Dark Brand Package",
            "src_badge": "--package examples/x",
            "ingest_args": ["--package", str(REPO_ROOT / "examples" / "x")],
            "hw_slot": "macbook-pro",
            "screen": screens_dir / "macbook_midnight.png",
            "cutout": "proled",
            "hero_word": "X Pro",
            "hero_recipe_override": "glass-obsidian",
            "hero_mood_override": "obsidian",
        },
        {
            "key": "calculator",
            "title": "macOS Calculator.app Bundle",
            "src_badge": "--app /System/Applications/Calculator.app",
            "ingest_args": ["--app", "/System/Applications/Calculator.app"],
            "hw_slot": "macbook-air",
            "screen": screens_dir / "macbook_starlight.png",
            "cutout": "notch",
            "hero_word": "Calculator",
            "hero_recipe_override": "glass-milky",
            "hero_mood_override": "vivid",
        },
    ]

    W, H = 3600, 2100
    M = 48
    COL_GAP = 36
    COL_W = round((W - 2 * M - 2 * COL_GAP) / 3.0)  # 1144

    HERO_W = COL_W
    HERO_H = 546

    results = []
    for t in targets:
        out_dir = ing_root / t["key"]
        if out_dir.exists():
            shutil.rmtree(out_dir)
        # 1. Run tools/ingest_brand.py LIVE
        ing_stdout = run(["python3", str(TOOLS_DIR / "ingest_brand.py")] + t["ingest_args"] + ["--out", str(out_dir), "--json"])
        ing_report = json.loads(ing_stdout)
        brand_json_path = out_dir / "brand.json"
        brand_data = json.loads(brand_json_path.read_text())

        # 2. Run tools/curate_style.py LIVE
        cur_stdout = run(["python3", str(TOOLS_DIR / "curate_style.py"), "--brand", str(brand_json_path), "--template", "macos", "--json"])
        cur_data = json.loads(cur_stdout)

        # 3. Composite brand UI into the EXACT auto-curated hardware bezel
        hw_pick = cur_data["hardware"][t["hw_slot"]]
        bezel_id = hw_pick["bezel"]
        hw_png = out_dir / f"curated-{bezel_id}.png"
        bezel_composite(t["screen"], bezel_id, hw_pick.get("cutout_type", t["cutout"]), hw_png, width=1040, pad=16)

        # 4. Render brand-adaptive Liquid Glass hero via tools/hero.sh using ingested colors + curated style
        wp_hero = cur_data["wallpapers"]["hero"]
        hero_style = wp_hero.get("style", "aurora")
        hero_mood = t.get("hero_mood_override") or wp_hero.get("mood", "vivid")
        hero_recipe = t.get("hero_recipe_override") or ("glass-obsidian" if hero_mood == "obsidian" else "glass-milky")
        cols = brand_data["colors"]
        hero_png = out_dir / "auto-hero.png"
        run(
            [
                "bash",
                str(TOOLS_DIR / "hero.sh"),
                str(hero_png),
                str(HERO_W),
                str(HERO_H),
                t["hero_word"],
                hero_recipe,
                "--primary",
                cols["primary"],
                "--secondary",
                cols["secondary"],
                "--style",
                hero_style,
                "--mood",
                hero_mood,
                "--seed",
                "2",
            ]
        )

        results.append(
            {
                "spec": t,
                "out_dir": out_dir,
                "ingest": ing_report,
                "brand": brand_data,
                "curate": cur_data,
                "hw_pick": hw_pick,
                "hw_png": hw_png,
                "hero_png": hero_png,
                "hero_style": hero_style,
                "hero_mood": hero_mood,
            }
        )

    tiles = header_tiles(
        W,
        "Live Brand Ingestion & Autonomous Style Curation",
        "Executed live via tools/ingest_brand.py + tools/curate_style.py across 2 brand packages and 1 installed macOS .app bundle",
        "preview-06-brand-ingestion-and-curator.png",
    )

    def hex_is_dark(h):
        h = h.lstrip("#")
        def lin(c):
            c = c / 255.0
            return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        r, g, b = lin(int(h[0:2], 16)), lin(int(h[2:4], 16)), lin(int(h[4:6], 16))
        lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        # Compare WCAG contrast against white vs #1D1D1F
        c_white = (1.05) / (lum + 0.05)
        c_black = (lum + 0.05) / (0.012 + 0.05)
        return c_white >= c_black

    y0 = 132
    ROW_GAP = 20
    H_ID = 280
    H_PAL = 224
    H_HW = 774
    # H_HERO = 546 -> total: 132 + 280 + 20 + 224 + 20 + 774 + 20 + 546 = 2016 (84 px clean bottom margin -> fits 2100!)

    for col_idx, res in enumerate(results):
        cx = M + col_idx * (COL_W + COL_GAP)
        t = res["spec"]
        brand = res["brand"]
        cur = res["curate"]
        cols = brand["colors"]
        contrast = res["ingest"]["palette_synthesis"]["contrast"]
        analysis = cur["color_analysis"]
        hw_pick = res["hw_pick"]

        icon_path = res["out_dir"] / "brand-assets" / "app-icon.png"

        # Row 1: Identity & Imported App Icon Card
        tiles.append(
            {
                "id": f"{t['key']}-id",
                "rect": [cx, y0, COL_W, H_ID],
                "radius": 36,
                "bg": "#FFFFFF",
                "layers": [fit_layer(icon_path, 38, 42, 196, 196, shadow={"y": 10, "blur": 24, "alpha": 0.16})],
                "headline": {
                    "lines": [
                        {"text": brand["name"], "px": 42, "weight": "bold", "color": INK_DARK},
                        {"text": f"v{brand.get('version', '1.0')}  |  {analysis['hue_family']} ({analysis['temperature']}, {analysis['chroma_energy']})", "px": 22, "weight": "semibold", "color": cols["primary"] if contrast.get("primary_on_light", 4.5) >= 3.0 else INK_MUTED},
                        {"text": t["src_badge"], "px": 19, "weight": "medium", "color": INK_MUTED},
                        {"text": f"WCAG light {contrast['light_ratio']}:1  |  dark {contrast['dark_ratio']}:1  |  primary/dark {contrast['primary_on_dark']}:1", "px": 18, "weight": "medium", "color": INK_MUTED},
                    ],
                    "leading": 1.38,
                    "align": "left",
                    "pos": "center",
                    "box": [272, 24, COL_W - 304, H_ID - 48],
                },
            }
        )

        # Row 2: 5 Auto-Extracted Palette Swatches
        y_pal = y0 + H_ID + ROW_GAP
        sw_gap = 14
        sw_w = round((COL_W - 4 * sw_gap) / 5.0)
        accent_mid = cols["accent_gradient"][1] if len(cols.get("accent_gradient", [])) >= 2 else cols["primary"]
        swatches = [
            ("Primary", cols["primary"]),
            ("Secondary", cols["secondary"]),
            ("Accent Mid", accent_mid),
            ("Dark Surface", cols["surface_dark"]),
            ("Light Surface", cols["surface_light"]),
        ]
        for s_idx, (sname, shex) in enumerate(swatches):
            sx = cx + s_idx * (sw_w + sw_gap)
            is_d = hex_is_dark(shex)
            tiles.append(
                {
                    "id": f"{t['key']}-sw-{s_idx}",
                    "rect": [sx, y_pal, sw_w, H_PAL],
                    "radius": 28,
                    "bg": shex,
                    "label": {
                        "lines": [
                            {"text": sname, "px": 20, "weight": "semibold", "color": INK_LIGHT if is_d else INK_DARK},
                            {"text": shex.upper(), "px": 22, "weight": "bold", "color": "#FFFFFFE8" if is_d else "#1D1D1FD8"},
                        ],
                        "leading": 1.32,
                        "pos": "bottom",
                        "inset": 24,
                        "inset_x": 12,
                    },
                }
            )

        # Row 3: Auto-Curated Hardware Colorway Framing Brand UI
        y_hw = y_pal + H_PAL + ROW_GAP
        hw_dark = bool(analysis.get("prefers_dark_hardware", False))
        hw_bg = (
            {"solid": "#0F0E0D", "studio_spotlight": {"color": cols["primary"], "opacity": 0.22, "center": [0.5, 0.22]}}
            if hw_dark
            else {"solid": "#FFFFFF", "caustic_bands": {"color": cols["primary"], "accent_color": cols["secondary"], "opacity": 0.08}}
        )
        rationale = hw_pick.get("rationale", "")
        if len(rationale) > 94:
            rationale = rationale[:91].rsplit(" ", 1)[0] + "..."
        tiles.append(
            {
                "id": f"{t['key']}-hw",
                "rect": [cx, y_hw, COL_W, H_HW],
                "radius": 38,
                "bg": hw_bg,
                "layers": [fit_layer(res["hw_png"], 56, 40, COL_W - 112, H_HW - 196)],
                "label": {
                    "lines": [
                        {"text": f"Auto-Curated Hardware: {hw_pick['bezel']}", "px": 26, "weight": "semibold", "color": INK_LIGHT if hw_dark else INK_DARK},
                        {"text": rationale, "px": 19, "weight": "medium", "color": INK_LIGHT_MUTED if hw_dark else INK_MUTED},
                    ],
                    "leading": 1.30,
                    "pos": "bottom",
                    "inset": 30,
                    "inset_x": 28,
                },
            }
        )

        # Row 4: Auto-Generated Brand-Adaptive Liquid Glass Hero
        y_hero = y_hw + H_HW + ROW_GAP
        tiles.append(
            {
                "id": f"{t['key']}-hero",
                "rect": [cx, y_hero, HERO_W, HERO_H],
                "radius": 38,
                "bg": {"image": str(res["hero_png"]), "crop": [0, 0, HERO_W, HERO_H]},
                "label": {
                    "text": f"Auto-Generated Liquid Glass Hero  |  style={res['hero_style']}  |  mood={res['hero_mood']}",
                    "px": 21,
                    "weight": "semibold",
                    "color": "#FFFFFFE0",
                    "pos": "bottom",
                    "inset": 22,
                    "inset_x": 24,
                },
            }
        )

    compose_board(
        {"canvas": {"w": W, "h": H, "field": FIELD_HEX, "version": 3}, "radius": 36, "tiles": tiles},
        PREVIEWS_DIR / "preview-06-brand-ingestion-and-curator.png",
        "06",
    )


def main():
    global WORK_DIR
    ap = argparse.ArgumentParser(description="Generate all 6 BentoKit v4 visual preview boards")
    ap.add_argument("--only", default="1,2,3,4,5,6", help="Comma-separated board numbers to render (default: 1,2,3,4,5,6)")
    ap.add_argument("--keep-tmp", action="store_true", help="Keep temporary work directory after rendering")
    args = ap.parse_args()

    wanted = {int(x.strip()) for x in args.only.split(",") if x.strip()}
    WORK_DIR = Path(tempfile.mkdtemp(prefix="bentokit-previews-"))
    PREVIEWS_DIR.mkdir(parents=True, exist_ok=True)

    try:
        screens_dir = None
        if wanted & {1, 2, 3, 4, 6}:
            screens_dir = ensure_screens()

        if 1 in wanted:
            build_board_1(screens_dir)
        if 2 in wanted:
            build_board_2(screens_dir)
        if 3 in wanted:
            build_board_3(screens_dir)
        if 4 in wanted:
            build_board_4(screens_dir)
        if 5 in wanted:
            build_board_5()
        if 6 in wanted:
            build_board_6(screens_dir)
    finally:
        if not args.keep_tmp and WORK_DIR and WORK_DIR.exists():
            shutil.rmtree(WORK_DIR)
            print(f"[CLEAN] Removed {WORK_DIR}")
        elif args.keep_tmp and WORK_DIR:
            print(f"[KEEP] Temporary work directory retained at {WORK_DIR}")


if __name__ == "__main__":
    main()
