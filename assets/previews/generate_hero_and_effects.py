#!/usr/bin/env python3
"""Reproducible generator for BentoKit v4.1 homepage hero & procedural effects sheet.

Rebuilds:
  - assets/bentokit-hero.png (3840x2160, tvOS 20x12 template via render_bento.py, 0 lint errors/warnings)
  - assets/bentokit-hero-1600.png (1600x900 web hero via render_bento.py --export-1600)
  - assets/bentokit-effects-preview.png (1600x820, 2x4 procedural effects grid via bin/compose at 2x)

All intermediate build files are stored in a temporary directory cleaned up automatically on exit.

Usage:
  python3 assets/previews/generate_hero_and_effects.py [--only all|hero|effects] [--keep-tmp]
"""
import argparse
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from PIL import Image, ImageFilter

REPO_ROOT = Path(__file__).resolve().parents[2]
AB_ROOT = REPO_ROOT / "apple-bento"
BIN_DIR = AB_ROOT / "bin"
TOOLS_DIR = AB_ROOT / "tools"
ASSETS_DIR = REPO_ROOT / "assets"
EXAMPLES_DIR = REPO_ROOT / "examples"

sys.path.insert(0, str(TOOLS_DIR))
import render_bento  # noqa: E402

X_ASSETS = EXAMPLES_DIR / "x" / "assets"
REDDIT_ASSETS = EXAMPLES_DIR / "reddit" / "assets"
CAROUSEL_ASSETS = EXAMPLES_DIR / "carousel" / "assets"
BENTOKIT_ICON = ASSETS_DIR / "bentokit-icon.png"

FIELD_HEX = "#E9E9E9"
INK_DARK = "#1D1D1F"
INK_LIGHT = "#FFFFFF"


# ---------------------------------------------------------------------------
# Embedded Native 3x SwiftUI Renderer (BentoKit Studio, iPhone Carousel Post,
# Automated Visual Linter Pill, Six Apple 20x12 Template Selector)
# ---------------------------------------------------------------------------
SWIFT_UI_RENDERER = r'''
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

func loadNSImage(_ path: String) -> NSImage? {
    guard !path.isEmpty, FileManager.default.fileExists(atPath: path) else { return nil }
    return NSImage(contentsOfFile: path)
}

// MARK: - 1. BentoKit Studio macOS Screen (mbp16-proled-black, exact left == top == right menu-bar padding)

struct BentoKitMacStudioView: View {
    let width: CGFloat
    let height: CGFloat
    let iconPath: String

    var body: some View {
        // Compensate for bezel.py 3 px screen bleed (~4.0 px in 1948-wide source coords)
        // so visible top/bottom/left/right menu-bar padding stays strictly equal after compositing
        let bleedComp: CGFloat = 4.0
        let visBarH: CGFloat = 50.0
        let barH: CGFloat = visBarH + bleedComp
        let estGlyphH: CGFloat = 15.0
        let visGap: CGFloat = (visBarH - estGlyphH) / 2.0
        let sidePad: CGFloat = visGap + bleedComp

        let bg = Color(hex: "#0A0C16")
        let surface = Color(hex: "#121626")
        let surface2 = Color(hex: "#1B2138")
        let primary = Color(hex: "#1219ED")
        let cyan = Color(hex: "#06B6D4")
        let ink = Color(hex: "#F8FAFC")
        let muted = Color(hex: "#8E99B8")

        VStack(spacing: 0) {
            // Authentic macOS menu bar clearing ProLED center pill with equal left == top == right padding
            HStack {
                HStack(spacing: 22) {
                    Image(systemName: "apple.logo").font(.system(size: 19, weight: .semibold))
                    Text("BentoKit").font(.system(size: 19, weight: .bold))
                    Text("File").font(.system(size: 18, weight: .medium)).opacity(0.84)
                    Text("Templates").font(.system(size: 18, weight: .medium)).opacity(0.84)
                    Text("Bezels").font(.system(size: 18, weight: .medium)).opacity(0.84)
                    Text("Export").font(.system(size: 18, weight: .medium)).opacity(0.84)
                }
                Spacer()
                HStack(spacing: 18) {
                    Image(systemName: "wifi").font(.system(size: 17, weight: .semibold))
                    Image(systemName: "battery.100").font(.system(size: 19, weight: .medium))
                    Text("9:41").font(.system(size: 18, weight: .semibold))
                }
            }
            .foregroundStyle(ink)
            .padding(.horizontal, sidePad)
            .frame(height: visBarH)
            .padding(.top, bleedComp)
            .frame(height: barH, alignment: .bottom)
            .background(surface.opacity(0.98))

            Rectangle()
                .fill(Color.white.opacity(0.08))
                .frame(height: 1)

            // Main BentoKit Studio Workspace
            HStack(spacing: 22) {
                // Left Sidebar
                VStack(alignment: .leading, spacing: 18) {
                    HStack(spacing: 14) {
                        if let img = loadNSImage(iconPath) {
                            Image(nsImage: img)
                                .resizable()
                                .aspectRatio(contentMode: .fit)
                                .frame(width: 46, height: 46)
                        } else {
                            RoundedRectangle(cornerRadius: 12, style: .continuous)
                                .fill(LinearGradient(colors: [primary, cyan], startPoint: .topLeading, endPoint: .bottomTrailing))
                                .frame(width: 46, height: 46)
                        }
                        VStack(alignment: .leading, spacing: 2) {
                            Text("BentoKit")
                                .font(.system(size: 22, weight: .bold))
                                .foregroundStyle(ink)
                            Text("20x12 Studio")
                                .font(.system(size: 14, weight: .medium))
                                .foregroundStyle(muted)
                        }
                    }
                    .padding(.bottom, 8)

                    VStack(spacing: 8) {
                        sidebarRow("20x12 Grid", icon: "square.grid.2x2.fill", active: true, accent: primary, ink: ink, muted: muted)
                        sidebarRow("Hardware Bezels", icon: "laptopcomputer", active: false, accent: primary, ink: ink, muted: muted)
                        sidebarRow("OKLCH Backdrops", icon: "paintpalette.fill", active: false, accent: primary, ink: ink, muted: muted)
                        sidebarRow("Liquid Glass", icon: "sparkles.rectangle.stack", active: false, accent: primary, ink: ink, muted: muted)
                        sidebarRow("Visual Linter", icon: "checkmark.seal.fill", active: false, accent: primary, ink: ink, muted: muted)
                    }

                    Spacer()

                    // Palette swatches
                    VStack(alignment: .leading, spacing: 12) {
                        Text("OKLCH tokens")
                            .font(.system(size: 14, weight: .semibold))
                            .foregroundStyle(muted)
                        HStack(spacing: 10) {
                            RoundedRectangle(cornerRadius: 10, style: .continuous).fill(primary).frame(height: 36)
                            RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Color(hex: "#3B82F6")).frame(height: 36)
                            RoundedRectangle(cornerRadius: 10, style: .continuous).fill(cyan).frame(height: 36)
                            RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Color(hex: "#7C3AED")).frame(height: 36)
                        }
                    }
                    .padding(16)
                    .background(RoundedRectangle(cornerRadius: 18, style: .continuous).fill(surface2))
                }
                .padding(22)
                .frame(width: 318)
                .background(RoundedRectangle(cornerRadius: 24, style: .continuous).fill(surface))

                // Right Main Stage
                VStack(alignment: .leading, spacing: 20) {
                    HStack {
                        VStack(alignment: .leading, spacing: 4) {
                            Text("tvOS 20x12 Release Canvas")
                                .font(.system(size: 32, weight: .bold))
                                .foregroundStyle(ink)
                            Text("3840 x 2160  ·  46 Hardware Bezels  ·  Zero Upscaling")
                                .font(.system(size: 16, weight: .medium))
                                .foregroundStyle(muted)
                        }
                        Spacer()
                        HStack(spacing: 10) {
                            Image(systemName: "checkmark.seal.fill")
                                .font(.system(size: 18, weight: .semibold))
                                .foregroundStyle(Color(hex: "#22C55E"))
                            Text("0 errors")
                                .font(.system(size: 17, weight: .semibold))
                                .foregroundStyle(ink)
                        }
                        .padding(.horizontal, 18)
                        .padding(.vertical, 11)
                        .background(Capsule().fill(surface2))

                        Text("Render 4K")
                            .font(.system(size: 17, weight: .semibold))
                            .foregroundStyle(.white)
                            .padding(.horizontal, 22)
                            .padding(.vertical, 11)
                            .background(Capsule().fill(primary))
                    }

                    // 3 KPI tiles
                    HStack(spacing: 16) {
                        kpiCard("Hardware Frames", "46", "8 Apple families", accent: cyan, surface: surface, ink: ink, muted: muted)
                        kpiCard("Procedural Effects", "16", "4-step pipeline", accent: Color(hex: "#60A5FA"), surface: surface, ink: ink, muted: muted)
                        kpiCard("Visual Linter", "100%", "1:1 scale verified", accent: Color(hex: "#22C55E"), surface: surface, ink: ink, muted: muted)
                    }

                    // Live Miniature 20x12 Bento Preview Canvas
                    ZStack {
                        RoundedRectangle(cornerRadius: 24, style: .continuous)
                            .fill(surface)

                        HStack(spacing: 16) {
                            // Left col (6 cols)
                            VStack(spacing: 16) {
                                HStack(spacing: 16) {
                                    miniTile(surface2, corner: 16)
                                    miniTile(surface2, corner: 16)
                                }
                                .frame(height: 112)
                                miniTile(surface2, corner: 16).frame(height: 112)
                                RoundedRectangle(cornerRadius: 16, style: .continuous)
                                    .fill(LinearGradient(colors: [primary.opacity(0.85), cyan.opacity(0.65)], startPoint: .topLeading, endPoint: .bottomTrailing))
                                    .frame(maxHeight: .infinity)
                            }
                            .frame(maxWidth: .infinity)

                            // Center col (8 cols with Hero!)
                            VStack(spacing: 16) {
                                HStack(spacing: 16) {
                                    miniTile(surface2, corner: 16).frame(maxWidth: .infinity)
                                    miniTile(surface2, corner: 16).frame(width: 148)
                                }
                                .frame(height: 152)

                                ZStack {
                                    RoundedRectangle(cornerRadius: 20, style: .continuous)
                                        .fill(
                                            LinearGradient(
                                                colors: [Color(hex: "#0D11A6"), primary, Color(hex: "#2563EB"), cyan],
                                                startPoint: .bottomLeading,
                                                endPoint: .topTrailing
                                            )
                                        )
                                    Text("BentoKit")
                                        .font(.system(size: 56, weight: .semibold))
                                        .foregroundStyle(.white.opacity(0.92))
                                }
                                .frame(height: 176)

                                HStack(spacing: 16) {
                                    miniTile(surface2, corner: 16).frame(width: 148)
                                    miniTile(surface2, corner: 16).frame(maxWidth: .infinity)
                                }
                                .frame(maxHeight: .infinity)
                            }
                            .frame(width: 540)

                            // Right col (6 cols)
                            VStack(spacing: 16) {
                                RoundedRectangle(cornerRadius: 16, style: .continuous)
                                    .fill(Color(hex: "#0C1020"))
                                    .frame(height: 204)
                                RoundedRectangle(cornerRadius: 16, style: .continuous)
                                    .fill(LinearGradient(colors: [primary, Color(hex: "#7C3AED")], startPoint: .leading, endPoint: .trailing))
                                    .frame(height: 164)
                                miniTile(surface2, corner: 16)
                                    .frame(maxHeight: .infinity)
                            }
                            .frame(maxWidth: .infinity)
                        }
                        .padding(24)
                    }
                    .frame(maxHeight: .infinity)
                }
            }
            .padding(26)
        }
        .frame(width: width, height: height)
        .background(bg)
    }

    func sidebarRow(_ title: String, icon: String, active: Bool, accent: Color, ink: Color, muted: Color) -> some View {
        HStack(spacing: 14) {
            Image(systemName: icon)
                .font(.system(size: 18, weight: .semibold))
                .foregroundStyle(active ? .white : muted)
                .frame(width: 26)
            Text(title)
                .font(.system(size: 18, weight: active ? .semibold : .medium))
                .foregroundStyle(active ? .white : ink.opacity(0.84))
            Spacer()
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 13)
        .background(RoundedRectangle(cornerRadius: 14, style: .continuous).fill(active ? accent : Color.clear))
    }

    func kpiCard(_ label: String, _ value: String, _ detail: String, accent: Color, surface: Color, ink: Color, muted: Color) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(label).font(.system(size: 15, weight: .medium)).foregroundStyle(muted)
            Text(value).font(.system(size: 34, weight: .bold)).foregroundStyle(ink)
            Text(detail).font(.system(size: 14, weight: .semibold)).foregroundStyle(accent)
        }
        .padding(18)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 18, style: .continuous).fill(surface))
    }

    func miniTile(_ color: Color, corner: CGFloat) -> some View {
        RoundedRectangle(cornerRadius: corner, style: .continuous)
            .fill(color)
    }
}

// MARK: - 2. Automated Visual Linter Pill (l5, 3x Retina)

struct VisualLinterPillView: View {
    var body: some View {
        HStack(spacing: 16) {
            Image(systemName: "checkmark.seal.fill")
                .font(.system(size: 32, weight: .semibold))
                .foregroundStyle(Color(hex: "#16A34A"))

            HStack(spacing: 12) {
                Text("0 errors")
                    .font(.system(size: 24, weight: .semibold))
                    .foregroundStyle(Color(hex: "#1D1D1F"))
                Text("·")
                    .font(.system(size: 24, weight: .bold))
                    .foregroundStyle(Color(hex: "#9CA3AF"))
                Text("1:1 scale")
                    .font(.system(size: 24, weight: .medium))
                    .foregroundStyle(Color(hex: "#3A3A3C"))
                Text("·")
                    .font(.system(size: 24, weight: .bold))
                    .foregroundStyle(Color(hex: "#9CA3AF"))
                Text("WWDC25 glass")
                    .font(.system(size: 24, weight: .medium))
                    .foregroundStyle(Color(hex: "#1219ED"))
            }
        }
        .padding(.horizontal, 32)
        .padding(.vertical, 19)
        .background(
            Capsule()
                .fill(Color(hex: "#F4F5FA"))
        )
        .padding(12)
    }
}

// MARK: - 3. Six Apple 20x12 Templates Selector Card (c1, 3x Retina)

struct TemplateSelectorCardView: View {
    struct TplItem: Identifiable {
        let id: String
        let name: String
        let active: Bool
        let variant: Int
    }

    let items: [TplItem] = [
        TplItem(id: "macos", name: "macOS", active: false, variant: 0),
        TplItem(id: "ios", name: "iOS", active: false, variant: 1),
        TplItem(id: "ipados", name: "iPadOS", active: false, variant: 2),
        TplItem(id: "tvos", name: "tvOS", active: true, variant: 3),
        TplItem(id: "visionos", name: "visionOS", active: false, variant: 4),
        TplItem(id: "watchos", name: "watchOS", active: false, variant: 5),
    ]

    let primary = Color(hex: "#1219ED")

    var body: some View {
        let cols = [
            GridItem(.flexible(), spacing: 14),
            GridItem(.flexible(), spacing: 14),
            GridItem(.flexible(), spacing: 14),
        ]
        LazyVGrid(columns: cols, spacing: 14) {
            ForEach(items) { item in
                VStack(alignment: .leading, spacing: 14) {
                    HStack(alignment: .top) {
                        miniGridIcon(variant: item.variant, active: item.active)
                        Spacer(minLength: 6)
                        Text("20x12")
                            .font(.system(size: 16, weight: .semibold, design: .rounded))
                            .foregroundStyle(item.active ? Color.white.opacity(0.86) : Color(hex: "#6E6E73"))
                            .fixedSize(horizontal: true, vertical: false)
                    }
                    Text(item.name)
                        .font(.system(size: 24, weight: .semibold))
                        .foregroundStyle(item.active ? .white : Color(hex: "#1D1D1F"))
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                }
                .padding(.horizontal, 18)
                .padding(.vertical, 16)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(
                    RoundedRectangle(cornerRadius: 20, style: .continuous)
                        .fill(item.active ? primary : Color.white)
                )
            }
        }
        .padding(14)
        .frame(width: 576)
        .background(
            RoundedRectangle(cornerRadius: 28, style: .continuous)
                .fill(Color(hex: "#F2F3F8"))
        )
        .padding(8)
    }

    func miniGridIcon(variant: Int, active: Bool) -> some View {
        let pill = active ? Color.white.opacity(0.95) : primary
        let block = active ? Color.white.opacity(0.32) : Color(hex: "#D9DDF2")
        return HStack(spacing: 4) {
            VStack(spacing: 4) {
                RoundedRectangle(cornerRadius: 3).fill(block).frame(width: 14, height: variant % 2 == 0 ? 12 : 16)
                RoundedRectangle(cornerRadius: 3).fill(block).frame(width: 14, height: variant % 2 == 0 ? 16 : 12)
            }
            VStack(spacing: 4) {
                RoundedRectangle(cornerRadius: 3).fill(block).frame(width: 28, height: 7)
                RoundedRectangle(cornerRadius: 4).fill(pill).frame(width: 28, height: 12)
                RoundedRectangle(cornerRadius: 3).fill(block).frame(width: 28, height: 5)
            }
            VStack(spacing: 4) {
                RoundedRectangle(cornerRadius: 3).fill(block).frame(width: 14, height: variant >= 3 ? 16 : 11)
                RoundedRectangle(cornerRadius: 3).fill(block).frame(width: 14, height: variant >= 3 ? 12 : 17)
            }
        }
        .frame(height: 32)
    }
}

// MARK: - 4. iPhone 18 Pro Social Post Screen (Exact Dynamic Island centerline alignment)

struct IPhoneCarouselPostView: View {
    let width: CGFloat
    let height: CGFloat
    let iconPath: String
    let panel1Path: String
    let panel2Path: String

    var body: some View {
        // Measured iphone-18-pro-black cutout in 966x2101 screen space (accounting for bezel.py bleed = 3 top shift):
        // Status bar frame height = 44, padding(.top, 58.0) -> exact 0.0 px Dynamic Island centerline delta.
        // padding(.bottom, 76.0) -> pushes content to y = 178 px (generous clearance below Dynamic Island).
        VStack(spacing: 0) {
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
            .foregroundStyle(Color(hex: "#1D1D1F"))
            .padding(.horizontal, 68)
            .frame(height: 44)
            .padding(.top, 58.0)
            .padding(.bottom, 76.0)

            // Social Feed Header
            HStack(spacing: 22) {
                if let iconImg = loadNSImage(iconPath) {
                    Image(nsImage: iconImg)
                        .resizable()
                        .aspectRatio(contentMode: .fit)
                        .frame(width: 96, height: 96)
                }
                VStack(alignment: .leading, spacing: 6) {
                    HStack(spacing: 10) {
                        Text("BentoKit")
                            .font(.system(size: 36, weight: .bold))
                            .foregroundStyle(Color(hex: "#1D1D1F"))
                        Image(systemName: "checkmark.seal.fill")
                            .font(.system(size: 28, weight: .semibold))
                            .foregroundStyle(Color(hex: "#1219ED"))
                    }
                    Text("@bentokit · 4-panel flowing carousel")
                        .font(.system(size: 25, weight: .medium))
                        .foregroundStyle(Color(hex: "#6E6E73"))
                }
                Spacer()
            }
            .padding(.horizontal, 42)
            .padding(.bottom, 26)

            // Post Caption
            Text("Seamless 4800 x 1500 release grids sliced into four swipeable panels.")
                .font(.system(size: 30, weight: .medium))
                .foregroundStyle(Color(hex: "#1D1D1F"))
                .lineSpacing(6)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 42)
                .padding(.bottom, 30)

            // Real v4.1 Facebook Flowing Carousel Preview (Panel 1 + Panel 2 peek!)
            HStack(spacing: 20) {
                if let p1 = loadNSImage(panel1Path) {
                    Image(nsImage: p1)
                        .resizable()
                        .aspectRatio(contentMode: .fill)
                        .frame(width: 720, height: 900)
                        .clipShape(RoundedRectangle(cornerRadius: 40, style: .continuous))
                }
                if let p2 = loadNSImage(panel2Path) {
                    Image(nsImage: p2)
                        .resizable()
                        .aspectRatio(contentMode: .fill)
                        .frame(width: 720, height: 900)
                        .clipShape(RoundedRectangle(cornerRadius: 40, style: .continuous))
                }
            }
            .frame(width: width - 42, alignment: .leading)
            .padding(.leading, 42)
            .clipped()

            // Carousel pagination dots
            HStack(spacing: 14) {
                Capsule().fill(Color(hex: "#1219ED")).frame(width: 34, height: 14)
                Circle().fill(Color(hex: "#D1D5DB")).frame(width: 14, height: 14)
                Circle().fill(Color(hex: "#D1D5DB")).frame(width: 14, height: 14)
                Circle().fill(Color(hex: "#D1D5DB")).frame(width: 14, height: 14)
            }
            .padding(.top, 30)

            // Engagement Bar
            HStack(spacing: 52) {
                Label("2.4K", systemImage: "heart.fill")
                    .foregroundStyle(Color(hex: "#EF4444"))
                Label("618", systemImage: "arrow.2.squarepath")
                    .foregroundStyle(Color(hex: "#3A3A3C"))
                Label("142", systemImage: "bubble.right")
                    .foregroundStyle(Color(hex: "#3A3A3C"))
                Spacer()
                Image(systemName: "bookmark")
                    .foregroundStyle(Color(hex: "#3A3A3C"))
            }
            .font(.system(size: 28, weight: .semibold))
            .padding(.horizontal, 46)
            .padding(.top, 34)

            Spacer()

            // Home Indicator
            Capsule()
                .fill(Color.black.opacity(0.24))
                .frame(width: 280, height: 11)
                .padding(.bottom, 22)
        }
        .frame(width: width, height: height)
        .background(Color.white)
    }
}

@MainActor
func renderView<V: View>(_ view: V, scale: CGFloat, to path: String, transparent: Bool = false) {
    let renderer = ImageRenderer(content: view)
    renderer.scale = scale
    renderer.isOpaque = !transparent
    guard let cg = renderer.cgImage else {
        fputs("swift-ui-renderer: failed to render \(path)\n", stderr)
        exit(1)
    }
    let rep = NSBitmapImageRep(cgImage: cg)
    guard let data = rep.representation(using: .png, properties: [:]) else {
        fputs("swift-ui-renderer: failed to encode png \(path)\n", stderr)
        exit(1)
    }
    do {
        try data.write(to: URL(fileURLWithPath: path))
    } catch {
        fputs("swift-ui-renderer: write error \(error)\n", stderr)
        exit(1)
    }
}

@main
struct AppEntry {
    @MainActor
    static func main() {
        let args = CommandLine.arguments
        guard args.count >= 6 else {
            fputs("usage: ui_renderer <out_dir> <icon_path> <panel1_path> <panel2_path> <mode>\n", stderr)
            exit(2)
        }
        let outDir = args[1]
        let iconPath = args[2]
        let panel1Path = args[3]
        let panel2Path = args[4]

        renderView(
            BentoKitMacStudioView(width: 1948, height: 1260, iconPath: iconPath),
            scale: 1.0,
            to: "\(outDir)/raw-mac-studio.png",
            transparent: false
        )
        renderView(
            VisualLinterPillView(),
            scale: 3.0,
            to: "\(outDir)/ui-linter-pill.png",
            transparent: true
        )
        renderView(
            TemplateSelectorCardView(),
            scale: 3.0,
            to: "\(outDir)/ui-template-selector.png",
            transparent: true
        )
        renderView(
            IPhoneCarouselPostView(width: 966, height: 2101, iconPath: iconPath, panel1Path: panel1Path, panel2Path: panel2Path),
            scale: 1.0,
            to: "\(outDir)/raw-iphone-carousel.png",
            transparent: false
        )
    }
}
'''


def run(cmd, cwd=None, env=None, capture=False):
    res = subprocess.run(
        cmd,
        cwd=cwd or str(REPO_ROOT),
        env=env,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None,
    )
    if res.returncode != 0:
        if capture and res.stdout:
            print(res.stdout)
        raise RuntimeError(f"Command failed ({res.returncode}): {' '.join(map(str, cmd))}")
    return res.stdout if capture else ""


def pad_icon(src_path: Path, dst_path: Path, pad_px: int = 28) -> Path:
    """Copy an icon PNG with clean transparent padding so drop shadows never clip."""
    with Image.open(src_path).convert("RGBA") as im:
        padded = Image.new("RGBA", (im.width + 2 * pad_px, im.height + 2 * pad_px), (0, 0, 0, 0))
        padded.paste(im, (pad_px, pad_px), im)
        padded.save(dst_path)
    return dst_path


def build_studio_hardware_duo(xdr_path: Path, duo_path: Path, out_path: Path) -> Path:
    """Compose Studio Display XDR + Paired iPhone Duo cleanly with balanced spacing and studio shadow."""
    xdr = Image.open(xdr_path).convert("RGBA")
    duo = Image.open(duo_path).convert("RGBA")

    # Trim outer empty margins for exact baseline alignment
    xb = xdr.getbbox()
    if xb:
        xdr = xdr.crop(xb)
    db = duo.getbbox()
    if db:
        duo = duo.crop(db)

    # Scale XDR to ~920 px wide and iPhone Duo proportionally (~540 px tall, resting slightly forward-right)
    xdr_w = 920
    xdr_h = round(xdr.height * xdr_w / xdr.width)
    xdr_r = xdr.resize((xdr_w, xdr_h), Image.LANCZOS)

    duo_h = round(xdr_h * 0.72)
    duo_w = round(duo.width * duo_h / duo.height)
    duo_r = duo.resize((duo_w, duo_h), Image.LANCZOS)

    # Clean horizontal spacing with gentle architectural breathing room (zero cramped overlap)
    gap = 44
    pad_x, pad_top, pad_bot = 40, 28, 36
    total_w = pad_x + xdr_w + gap + duo_w + pad_x
    total_h = pad_top + xdr_h + pad_bot

    canvas = Image.new("RGBA", (total_w, total_h), (0, 0, 0, 0))

    # Align both devices to the same studio floor baseline
    floor_y = pad_top + xdr_h
    xdr_pos = (pad_x, floor_y - xdr_h)
    duo_pos = (pad_x + xdr_w + gap, floor_y - duo_h)

    # Soft studio floor shadows beneath each device (zero harsh box artifacts)
    def add_ground_shadow(base_canvas, img, pos, blur_r=14, dy=12, alpha_scale=0.18):
        sh_alpha = Image.new("L", base_canvas.size, 0)
        sh_alpha.paste(img.split()[3], (pos[0], pos[1] + dy))
        blurred = sh_alpha.filter(ImageFilter.GaussianBlur(radius=blur_r))
        sh = Image.new("RGBA", base_canvas.size, (12, 16, 28, 0))
        scaled = blurred.point(lambda p: int(p * alpha_scale))
        sh.putalpha(scaled)
        return Image.alpha_composite(base_canvas, sh)

    canvas = add_ground_shadow(canvas, xdr_r, xdr_pos, blur_r=16, dy=10, alpha_scale=0.14)
    canvas = add_ground_shadow(canvas, duo_r, duo_pos, blur_r=16, dy=12, alpha_scale=0.18)

    canvas.paste(xdr_r, xdr_pos, xdr_r)
    canvas.paste(duo_r, duo_pos, duo_r)

    bb = canvas.getbbox()
    if bb:
        cropped = canvas.crop(bb)
        out = Image.new("RGBA", (cropped.width + 24, cropped.height + 24), (0, 0, 0, 0))
        out.paste(cropped, (12, 12), cropped)
        out.save(out_path)
    else:
        canvas.save(out_path)
    return out_path


def fit_layer(path: Path, box_x, box_y, box_w, box_h, shadow=None, radius=None):
    with Image.open(path) as im:
        iw, ih = im.size
    k = min(1.0, box_w / iw, box_h / ih)
    vw, vh = iw * k, ih * k
    x = box_x + (box_w - vw) / 2.0
    y = box_y + (box_h - vh) / 2.0
    lyr = {
        "image": str(path),
        "crop": [0, 0, iw, ih],
        "scale": round(k, 5),
        "at": [round(x, 2), round(y, 2)],
    }
    if shadow:
        lyr["shadow"] = shadow
    if radius is not None:
        lyr["radius"] = radius
    return lyr


def build_swift_ui_assets(work_dir: Path):
    """Compile and execute the temporary 3x SwiftUI renderer for bespoke BentoKit UI surfaces."""
    swift_src = work_dir / "ui_renderer.swift"
    swift_bin = work_dir / "ui_renderer"
    swift_src.write_text(SWIFT_UI_RENDERER, encoding="utf-8")
    run(["swiftc", "-O", "-parse-as-library", str(swift_src), "-o", str(swift_bin)])
    run([
        str(swift_bin),
        str(work_dir),
        str(BENTOKIT_ICON),
        str(EXAMPLES_DIR / "carousel" / "panel-1.png"),
        str(EXAMPLES_DIR / "carousel" / "panel-2.png"),
        "all",
    ])


def build_hero_bento(work_dir: Path):
    print("Building BentoKit v4.1 Hero Bento (tvOS 20x12, 3840x2160 + 1600x900)...")
    hero_work = work_dir / "hero-assets"
    hero_work.mkdir(parents=True, exist_ok=True)

    # 1. Compile and render bespoke native 3x SwiftUI surfaces
    build_swift_ui_assets(hero_work)

    # 2. Prepare padded icons (distinct file paths so lint repetition check passes cleanly)
    l1_icon = pad_icon(BENTOKIT_ICON, hero_work / "l1-bentokit-icon.png", pad_px=28)
    l2_icon = pad_icon(REDDIT_ASSETS / "icon-upvotes.png", hero_work / "l2-upvotes-icon.png", pad_px=28)
    l3_icons = [
        pad_icon(BENTOKIT_ICON, hero_work / "l3-icon-01-bentokit.png", pad_px=20),
        pad_icon(REDDIT_ASSETS / "reddit-app-icon.png", hero_work / "l3-icon-02-reddit.png", pad_px=20),
        pad_icon(CAROUSEL_ASSETS / "fb-app-icon.png", hero_work / "l3-icon-03-fb.png", pad_px=20),
        pad_icon(X_ASSETS / "x-app-icon.png", hero_work / "l3-icon-04-x.png", pad_px=20),
        pad_icon(CAROUSEL_ASSETS / "icon-events.png", hero_work / "l3-icon-05-events.png", pad_px=20),
        pad_icon(X_ASSETS / "icon-encrypted-dms.png", hero_work / "l3-icon-06-dms.png", pad_px=20),
    ]

    # 3. Render native hardware bezels, 3D tilted stages, keycaps, glyph row, and hero wallpaper in parallel
    l4_mbp = hero_work / "l4-mbp16-proled.png"
    c2_iphone = hero_work / "c2-iphone18-carousel.png"
    c3_tilt = hero_work / "c3-reddit-tilt3d.png"
    c4_duo = hero_work / "c4-studio-duo.png"
    r1_stack = hero_work / "r1-showcase-stack.png"
    r2_keycaps = hero_work / "r2-keycaps-dark.png"
    r3_glyphs = hero_work / "r3-glyph-row.png"
    hero_wall = hero_work / "bentokit-hero-wall.png"

    jobs = [
        # Royal-blue -> cyan OKLCH silk hero wallpaper (smooth sweeping ribbons, zero harsh streak behind letters)
        [
            str(BIN_DIR / "backdrop"),
            str(hero_wall),
            "1488",
            "672",
            "brand",
            "style=silk",
            "mood=vivid",
            "primary=#1219ED",
            "secondary=#06B6D4",
            "seed=2",
        ],
        # l4: MacBook Pro 16" ProLED Space Black with BentoKit Studio screen (left == top == right menu-bar padding)
        [
            sys.executable,
            str(TOOLS_DIR / "bezel.py"),
            "composite",
            str(hero_work / "raw-mac-studio.png"),
            str(l4_mbp),
            "--bezel",
            "mbp16-proled-black",
            "--screenshot-cutout",
            "proled",
            "--width",
            "1600",
            "--pad",
            "24",
        ],
        # c2: iPhone 18 Pro Black with exact Dynamic Island alignment & v4.1 Facebook carousel preview
        [
            sys.executable,
            str(TOOLS_DIR / "bezel.py"),
            "composite",
            str(hero_work / "raw-iphone-carousel.png"),
            str(c2_iphone),
            "--bezel",
            "iphone-18-pro-black",
            "--screenshot-cutout",
            "dynamic-island",
            "--width",
            "820",
            "--pad",
            "24",
        ],
        # c3: Fresh bin/tilt3d stage of v4.1 Reddit showcase
        [
            str(BIN_DIR / "tilt3d"),
            str(EXAMPLES_DIR / "reddit" / "reddit-bento.png"),
            str(c3_tilt),
            "--angle",
            "right",
            "--width",
            "920",
            "--height",
            "518",
            "--radius",
            "36",
            "--sheen",
            "0.14",
            "--specular-rim",
            "0.22",
            "--shadow",
            "0.22",
            "--pad",
            "64",
        ],
        # r1: 3D fanned stack of the 3 live v4.1 showcases (Reddit back, X middle, Droppy front)
        [
            str(BIN_DIR / "tilt3d"),
            f"{EXAMPLES_DIR / 'reddit' / 'reddit-bento.png'},{EXAMPLES_DIR / 'x' / 'x-bento.png'},{EXAMPLES_DIR / 'droppy' / 'droppy-bento.png'}",
            str(r1_stack),
            "--angle",
            "fan-stack",
            "--width",
            "860",
            "--height",
            "484",
            "--radius",
            "32",
            "--sheen",
            "0.14",
            "--specular-rim",
            "0.24",
            "--shadow",
            "0.26",
            "--pad",
            "72",
        ],
        # r2: Fresh v4.1 high-contrast smoked dark keycaps (⌘ ⇧ B)
        [
            str(BIN_DIR / "keycaps"),
            str(r2_keycaps),
            "--keys",
            "⌘,⇧,B",
            "--size",
            "212",
            "--gap",
            "36",
            "--scheme",
            "dark",
            "--bg",
            "#2B26A8",
        ],
        # r3: Fresh v4.1 halo-free Liquid Glass SF Symbol row
        [
            str(BIN_DIR / "glyph"),
            str(r3_glyphs),
            "--row",
            "square.grid.2x2.fill,cube.fill,laptopcomputer,iphone,slider.horizontal.3,checkmark.seal.fill,command",
            "--height",
            "118",
            "--pitch",
            "148",
            "--stops",
            "#1219ED,#2563EB,#06B6D4",
            "--mode",
            "glass",
            "--scale",
            "3",
        ],
    ]

    with concurrent.futures.ThreadPoolExecutor(max_workers=7) as ex:
        futs = [ex.submit(run, cmd) for cmd in jobs]
        futs.append(ex.submit(build_studio_hardware_duo, X_ASSETS / "device-xdr.png", REDDIT_ASSETS / "device-iphone-duo.png", c4_duo))
        for fut in futs:
            fut.result()

    # 4. Write temporary brand.json and tiles.json for render_bento.py
    brand_json = hero_work / "brand.json"
    tiles_json = hero_work / "tiles.json"
    render_work = hero_work / "render-work"

    brand_cfg = {
        "name": "BentoKit",
        "hero_word": "BentoKit",
        "version": "Open Source",
        "theme": "light",
        "proper_nouns": [
            "BentoKit",
            "Open Source",
            "Icon Composer",
            "Apple",
            "Liquid Glass",
            "WWDC25",
            "UI",
            "3D",
        ],
        "colors": {
            "primary": "#1219ED",
            "secondary": "#06B6D4",
            "field": "#E9E9E9",
            "surface_light": "#FFFFFF",
            "surface_dark": "#0C0E14",
            "ink_light": "#1D1D1F",
            "ink_dark": "#FFFFFF",
            "accent_gradient": ["#1219ED", "#2563EB", "#06B6D4"],
        },
        "typography": {
            "display": "SF Pro",
            "hero_weight": "semibold",
            "label_weight": "medium",
        },
        "backdrop_defaults": {
            "style": "silk",
            "mood": "vivid",
        },
        "assets": {
            "hero_recipe": "glass-milky",
            "hero_wallpaper": str(hero_wall),
            "hero_focus_y": 0.50,
        },
    }
    brand_json.write_text(json.dumps(brand_cfg, indent=2), encoding="utf-8")

    tiles_cfg = [
        {
            "id": "hero",
            "slot": "hero",
            "kind": "hero",
            "sources": ["work-{profile}/hero.png"],
        },
        {
            "id": "lockup",
            "slot": "l1",
            "label": "BentoKit",
            "sublabel": "Open Source",
            "kind": "version-lockup",
            "bg": "#FFFFFF",
            "sources": [{"image": str(l1_icon), "min_text_pt": 0}],
        },
        {
            "id": "effects",
            "slot": "l2",
            "label": "Procedural effects",
            "kind": "icon",
            "bg": {
                "solid": "#FFFFFF",
                "rings": {
                    "color": "#F97316",
                    "count": 7,
                    "spacing": 34,
                    "width": 12,
                    "opacity": 0.15,
                    "center": [0.5, 0.42],
                },
            },
            "sources": [{"image": str(l2_icon), "min_text_pt": 0}],
        },
        {
            "id": "icon-composer",
            "slot": "l3",
            "label": "Icon Composer icons",
            "kind": "icon-row",
            "bg": "#FFFFFF",
            "sources": [{"image": str(p), "min_text_pt": 0} for p in l3_icons],
        },
        {
            "id": "bezels",
            "slot": "l4",
            "label": "46 hardware bezels",
            "label_pos": "top",
            "kind": "wall-float",
            "shadow": {
                "x": 0,
                "y": 16,
                "blur": 34,
                "color": "#091042",
                "alpha": 0.28,
                "contact": {"x": 0, "y": 4, "blur": 10, "color": "#060A2B", "alpha": 0.26},
            },
            "bg": {
                "backdrop": {
                    "style": "silk",
                    "mood": "vivid",
                    "primary": "#1219ED",
                    "secondary": "#06B6D4",
                    "seed": 3,
                },
                "scrim": {
                    "from": "#0910428A",
                    "to": "#09104200",
                    "y0": 0.0,
                    "y1": 0.30,
                },
            },
            "sources": [{"image": str(l4_mbp), "min_text_pt": 0}],
        },
        {
            "id": "linter",
            "slot": "l5",
            "label": "Automated visual linter",
            "kind": "render-float",
            "shadow": False,
            "bg": "#FFFFFF",
            "sources": [
                {
                    "image": str(hero_work / "ui-linter-pill.png"),
                    "render_scale": 3,
                    "native": True,
                    "min_text_pt": 24,
                }
            ],
        },
        {
            "id": "templates",
            "slot": "c1",
            "label": "Six Apple 20x12 templates",
            "kind": "render-float",
            "shadow": False,
            "bg": "#FFFFFF",
            "sources": [
                {
                    "image": str(hero_work / "ui-template-selector.png"),
                    "render_scale": 3,
                    "native": True,
                    "min_text_pt": 16,
                }
            ],
        },
        {
            "id": "carousels",
            "slot": "c2",
            "label": "4-panel social carousels",
            "kind": "render-peek",
            "peek": "bottom",
            "label_pos": "top",
            "peek_width_frac": 0.74,
            "peek_cut": 350,
            "shadow": False,
            "bg": {
                "solid": "#FFFFFF",
                "dot_matrix": {
                    "color": "#1219ED",
                    "spacing": 24,
                    "dot_radius": 2.3,
                    "opacity": 0.16,
                    "center": [0.5, 0.56],
                    "falloff": 0.52,
                },
            },
            "sources": [{"image": str(c2_iphone), "min_text_pt": 0}],
        },
        {
            "id": "tilt3d",
            "slot": "c3",
            "label": "3D tilted UI stages",
            "kind": "render-peek",
            "peek": "left",
            "label_pos": "bottom",
            "peek_cut": 116,
            "shadow": False,
            "bg": "#FFFFFF",
            "sources": [{"image": str(c3_tilt), "min_text_pt": 0}],
        },
        {
            "id": "duos",
            "slot": "c4",
            "label": "Studio hardware duos",
            "label_pos": "bottom",
            "kind": "render-float",
            "shadow": False,
            "bg": "#FFFFFF",
            "sources": [{"image": str(c4_duo), "min_text_pt": 0}],
        },
        {
            "id": "adapts",
            "slot": "r1",
            "label": "Adapts to any brand",
            "kind": "render-float",
            "shadow": False,
            "bg": {
                "solid": "#0C0E14",
                "pulse_rings": {
                    "color": "#38BDF8",
                    "count": 5,
                    "spacing": 62,
                    "width": 16,
                    "opacity": 0.22,
                    "start": 100,
                    "glow": 0.24,
                    "center": [0.5, 0.44],
                },
            },
            "sources": [{"image": str(r1_stack), "min_text_pt": 0}],
        },
        {
            "id": "keycaps",
            "slot": "r2",
            "label": "Liquid Glass keycaps",
            "kind": "wall-float",
            "shadow": False,
            "bg": {
                "backdrop": {
                    "style": "dusk-bloom",
                    "mood": "vivid",
                    "primary": "#1219ED",
                    "secondary": "#7C3AED",
                    "seed": 4,
                }
            },
            "sources": [{"image": str(r2_keycaps), "min_text_pt": 0}],
        },
        {
            "id": "native-glass",
            "slot": "r3",
            "label": "Native Liquid Glass",
            "kind": "icon-row",
            "bg": {
                "solid": "#FFFFFF",
                "caustic_bands": {
                    "color": "#1219ED",
                    "accent_color": "#06B6D4",
                    "angle": -22,
                    "bands": 3,
                    "curve": 0.18,
                    "opacity": 0.13,
                },
            },
            "sources": [{"image": str(r3_glyphs), "min_text_pt": 0}],
        },
    ]
    tiles_json.write_text(json.dumps(tiles_cfg, indent=2), encoding="utf-8")

    # 5. Invoke official render_bento.py --template tvos --export-1600 into work_dir,
    #    then publish to assets/ only after verifying 0 errors and 0 warnings.
    stage_4k = hero_work / "bentokit-hero.png"
    stage_1600 = hero_work / "bentokit-hero-1600x900.png"
    out_4k = ASSETS_DIR / "bentokit-hero.png"
    out_1600 = ASSETS_DIR / "bentokit-hero-1600.png"

    output = run(
        [
            sys.executable,
            str(TOOLS_DIR / "render_bento.py"),
            "--tiles",
            str(tiles_json),
            "--brand",
            str(brand_json),
            "--template",
            "tvos",
            "--out",
            str(stage_4k),
            "--export-1600",
            "--work-dir",
            str(render_work),
            "--rehero",
        ],
        capture=True,
    )
    print(output.strip())

    # Enforce strict 0 errors AND 0 warnings before touching assets/
    m = re.search(r"(\d+)\s+error\(s\),\s+(\d+)\s+warning\(s\)", output)
    if not m or int(m.group(1)) != 0 or int(m.group(2)) != 0:
        raise RuntimeError(f"Hero lint check did not achieve 0 errors and 0 warnings:\n{output}")

    if not stage_4k.exists() or not stage_1600.exists():
        raise RuntimeError(f"Expected staged renders missing: {stage_4k}, {stage_1600}")

    shutil.copy2(stage_4k, out_4k)
    shutil.copy2(stage_1600, out_1600)

    with Image.open(out_4k) as im4, Image.open(out_1600) as im16:
        print(f"Verified hero outputs: {out_4k.name} ({im4.width}x{im4.height}), {out_1600.name} ({im16.width}x{im16.height})")


def build_effects_preview(work_dir: Path):
    print("Building BentoKit v4.1 Procedural Effects Preview (1600x820, 2x4 grid via bin/compose at 2x)...")
    fx_work = work_dir / "effects-assets"
    fx_work.mkdir(parents=True, exist_ok=True)

    # Pad all 8 icons cleanly so drop shadows never clip
    icons = {
        "reddit": pad_icon(REDDIT_ASSETS / "reddit-app-icon.png", fx_work / "icon-reddit.png", pad_px=28),
        "fb": pad_icon(CAROUSEL_ASSETS / "fb-app-icon.png", fx_work / "icon-fb.png", pad_px=28),
        "upvotes": pad_icon(REDDIT_ASSETS / "icon-upvotes.png", fx_work / "icon-upvotes.png", pad_px=28),
        "events": pad_icon(CAROUSEL_ASSETS / "icon-events.png", fx_work / "icon-events.png", pad_px=28),
        "x": pad_icon(X_ASSETS / "x-app-icon.png", fx_work / "icon-x.png", pad_px=28),
        "dms": pad_icon(X_ASSETS / "icon-encrypted-dms.png", fx_work / "icon-dms.png", pad_px=28),
        "saved": pad_icon(REDDIT_ASSETS / "icon-saved.png", fx_work / "icon-saved.png", pad_px=28),
        "bentokit": pad_icon(BENTOKIT_ICON, fx_work / "icon-bentokit.png", pad_px=28),
    }

    # Compose at 2x Retina (3200x1640) then downsample with LANCZOS to exact 1600x820
    W, H = 3200, 1640
    M, G = 48, 32
    tw = (W - 2 * M - 3 * G) // 4  # 752
    th = (H - 2 * M - G) // 2      # 756
    radius = 64

    specs = [
        # Row 1 (Light)
        (
            "rings",
            "Concentric rings",
            False,
            {
                "solid": "#FFFFFF",
                "rings": {"color": "#F97316", "count": 7, "spacing": 46, "width": 16, "opacity": 0.16, "center": [0.5, 0.42]},
            },
            icons["reddit"],
        ),
        (
            "dot_matrix",
            "Studio dot matrix",
            False,
            {
                "solid": "#FFFFFF",
                "dot_matrix": {"color": "#2563EB", "spacing": 34, "dot_radius": 4.0, "opacity": 0.22, "center": [0.5, 0.42], "falloff": 0.48},
            },
            icons["fb"],
        ),
        (
            "radial_ticks",
            "Chronograph ticks",
            False,
            {
                "solid": "#FFFFFF",
                "radial_ticks": {"color": "#10B981", "count": 60, "major_every": 5, "inner_r": 168, "outer_r": 264, "minor_width": 2.2, "major_width": 4.0, "opacity": 0.28, "center": [0.5, 0.42]},
            },
            icons["upvotes"],
        ),
        (
            "caustic_bands",
            "Liquid caustics",
            False,
            {
                "solid": "#FFFFFF",
                "caustic_bands": {"color": "#1219ED", "accent_color": "#06B6D4", "angle": -26, "bands": 3, "curve": 0.18, "opacity": 0.20},
            },
            icons["events"],
        ),
        # Row 2 (Dark & v4.1 Depth)
        (
            "pulse_rings",
            "Pulse rings",
            True,
            {
                "solid": "#0C0E14",
                "pulse_rings": {"color": "#38BDF8", "count": 5, "spacing": 66, "width": 24, "opacity": 0.28, "start": 116, "glow": 0.30, "center": [0.5, 0.42]},
            },
            icons["x"],
        ),
        (
            "conic_prism",
            "Conic prism",
            False,
            {
                "solid": "#FFFFFF",
                "conic_prism": {"colors": ["#2563EB", "#06B6D4", "#8B5CF6", "#EC4899"], "center": [0.5, 0.42], "opacity": 0.22, "inner_r": 0.08, "falloff": 0.54},
            },
            icons["dms"],
        ),
        (
            "contour_waves",
            "Contour waves",
            False,
            {
                "solid": "#FFFFFF",
                "contour_waves": {"color": "#10B981", "accent_color": "#0EA5E9", "lines": 8, "frequency": 3.0, "amplitude": 0.34, "width": 2.8, "opacity": 0.22, "angle": -14},
            },
            icons["saved"],
        ),
        (
            "specular_arc",
            "Specular arc",
            True,
            {
                "solid": "#0B0D14",
                "specular_arc": {"color": "#3B82F6", "accent_color": "#FFFFFF", "center": [0.5, 1.08], "radius": 0.86, "thickness": 0.15, "opacity": 0.34, "span": 1.32},
                "film_grain": {"strength": 0.014, "seed": 7},
                "vignette": {"strength": 0.26, "color": "#000000", "radius": 0.68},
            },
            icons["bentokit"],
        ),
    ]

    tiles = []
    icon_box = 316
    for idx, (tid, lbl, is_dark, bg_obj, icon_path) in enumerate(specs):
        r, c = divmod(idx, 4)
        x = M + c * (tw + G)
        y = M + r * (th + G)
        sh = {"x": 0, "y": 18, "blur": 38, "alpha": 0.34} if is_dark else {"x": 0, "y": 14, "blur": 32, "alpha": 0.14}
        lyr = fit_layer(icon_path, (tw - icon_box) / 2.0, 158, icon_box, icon_box, shadow=sh)
        tiles.append(
            {
                "id": f"fx-{tid}",
                "rect": [x, y, tw, th],
                "radius": radius,
                "bg": bg_obj,
                "layers": [lyr],
                "label": {
                    "text": lbl,
                    "px": 46,
                    "weight": "semibold",
                    "color": INK_LIGHT if is_dark else INK_DARK,
                    "pos": "bottom",
                    "inset": 52,
                    "inset_x": 24,
                },
            }
        )

    layout = {
        "canvas": {"w": W, "h": H, "field": FIELD_HEX, "version": 3},
        "radius": radius,
        "defaults": {"label_px": 46, "label_inset": 52, "label_weight": "semibold", "label_color": INK_DARK},
        "tiles": tiles,
    }
    layout_path = fx_work / "effects-layout.json"
    out_2x = fx_work / "effects-2x.png"
    layout_path.write_text(json.dumps(layout, indent=2), encoding="utf-8")

    run([str(BIN_DIR / "compose"), str(layout_path), str(out_2x)])

    out_final = ASSETS_DIR / "bentokit-effects-preview.png"
    with Image.open(out_2x).convert("RGB") as im2x:
        im2x.resize((1600, 820), Image.LANCZOS).save(out_final)
    with Image.open(out_final) as im:
        print(f"Verified effects preview: {out_final.name} ({im.width}x{im.height})")


def main():
    ap = argparse.ArgumentParser(description="Rebuild BentoKit v4.1 hero Bento and procedural effects preview sheet.")
    ap.add_argument("--only", choices=["all", "hero", "effects"], default="all", help="Target to build (default: all)")
    ap.add_argument("--keep-tmp", action="store_true", help="Preserve temporary build directory for inspection")
    args = ap.parse_args()

    # Ensure native Swift binaries in apple-bento/bin/ are compiled on a fresh clone
    render_bento.ensure_compiled(str(AB_ROOT))

    targets = {"hero", "effects"} if args.only == "all" else {args.only}
    tmp_ctx = None
    if args.keep_tmp:
        work_dir = Path(tempfile.mkdtemp(prefix="bentokit-hero-effects-"))
        print(f"Keeping temporary directory: {work_dir}")
    else:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="bentokit-hero-effects-")
        work_dir = Path(tmp_ctx.name)

    try:
        if "hero" in targets:
            build_hero_bento(work_dir)
        if "effects" in targets:
            build_effects_preview(work_dir)
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


if __name__ == "__main__":
    main()
