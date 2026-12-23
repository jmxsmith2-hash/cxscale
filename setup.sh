#!/usr/bin/env bash
# Set up CXscale on macOS or Linux (one .venv here), like setup.bat on Windows: run  ./setup.sh
# It adds a CXscale launcher too: an app in ~/Applications on a Mac, a menu entry on Linux.
# It offers to download the LDraw parts library first, and fetches it while the rest installs; then it offers to get Blender (with Homebrew on a
# Mac, or downloaded into CXscale's folder on Linux, if you say yes) and opens CXscale. --yes answers yes to all of that; --no-launcher leaves the launcher out.
# Run without a terminal (as in CI) it asks nothing and only installs.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$root"

launcher=1
yes=0
for arg in "$@"; do
    case "$arg" in
        --no-launcher) launcher=0 ;;
        -y|--yes) yes=1 ;;
        *) echo "usage: ./setup.sh [--yes] [--no-launcher]"; exit 2 ;;
    esac
done

# ask "question": yes with --yes, no when nobody is at a terminal to answer, else what they type (Enter is yes)
ask() {
    [ "$yes" = 1 ] && return 0
    [ -t 0 ] || return 1
    printf "%s [Y/n] " "$1"
    read -r answer || return 1
    case "$answer" in [nN]*) return 1 ;; *) return 0 ;; esac
}

if [ ! -x .venv/bin/python ]; then
    # Python 3.11 or newer: the newest one on the PATH
    python=""
    for cmd in python3.13 python3.12 python3.11 python3 python; do
        if command -v "$cmd" >/dev/null 2>&1 \
            && "$cmd" -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" 2>/dev/null; then
            python="$cmd"
            break
        fi
    done
    if [ -z "$python" ]; then
        echo "Python 3.11 or newer is needed. Install it (python.org, Homebrew or your package manager), then run ./setup.sh again."
        exit 1
    fi
    if ! "$python" -m venv .venv; then
        echo "Could not make .venv. On Debian or Ubuntu, install python3-venv first (sudo apt install python3-venv)."
        exit 1
    fi
fi
# The LDraw parts library downloads while the rest installs (it needs nothing from CXscale), if it isn't here already
fetching=""
asked_ldraw=0
if ! .venv/bin/python scripts/fetch_ldraw.py --check >/dev/null 2>&1; then
    asked_ldraw=1
    echo "CXscale needs the LDraw parts library (the shapes of every brick part)."
    echo "  (Have BrickLink Studio? Say no: its library is found by itself.)"
    if ask "Download it into ~/.cxscale/ldraw while the rest installs? It is about 130 MB, done once."; then
        .venv/bin/python scripts/fetch_ldraw.py >/dev/null 2>&1 &
        fetching=$!
    else
        echo "  Later: open CXscale and press Download the LDraw library, or run: .venv/bin/cxscale setup"
    fi
fi

# uv installs the same packages several times quicker than pip, when it's there
if command -v uv >/dev/null 2>&1; then
    uv pip install --python .venv/bin/python -e .
else
    .venv/bin/python -m pip install --disable-pip-version-check --upgrade pip
    .venv/bin/python -m pip install --disable-pip-version-check -e .
fi

if [ "$launcher" = 1 ]; then
    case "$(uname -s)" in
        Darwin)
            # A small app that opens CXscale with no terminal window
            app="$HOME/Applications/CXscale.app"
            mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
            cat > "$app/Contents/MacOS/CXscale" <<EOF
#!/bin/sh
cd "$root" && exec "$root/.venv/bin/python" -m cxscale
EOF
            chmod +x "$app/Contents/MacOS/CXscale"
            cat > "$app/Contents/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>CXscale</string>
  <key>CFBundleIdentifier</key><string>org.cxscale.app</string>
  <key>CFBundleExecutable</key><string>CXscale</string>
  <key>CFBundleIconFile</key><string>CXscale</string>
  <key>CFBundlePackageType</key><string>APPL</string>
</dict></plist>
EOF
            # the icon: the .ico's biggest picture as a PNG, made into an .icns by macOS's own sips
            .venv/bin/python -c "from PIL import Image; Image.open('src/cxscale/app/static/cxscale.ico').save('$app/Contents/Resources/CXscale.png')"
            sips -s format icns "$app/Contents/Resources/CXscale.png" --out "$app/Contents/Resources/CXscale.icns" >/dev/null 2>&1 || true
            echo "Added CXscale to $HOME/Applications."
            ;;
        *)
            # A menu entry (most desktops show it in their app list) with the CXscale icon
            apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
            icons="${XDG_DATA_HOME:-$HOME/.local/share}/icons"
            mkdir -p "$apps" "$icons"
            .venv/bin/python -c "from PIL import Image; Image.open('src/cxscale/app/static/cxscale.ico').save('$icons/cxscale.png')"
            cat > "$apps/cxscale.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=CXscale
Comment=Print any brick set at 1x to 10x
Exec="$root/.venv/bin/python" -m cxscale
Path=$root
Icon=$icons/cxscale.png
Terminal=false
Categories=Graphics;3DGraphics;
EOF
            echo "Added CXscale to your applications menu ($apps/cxscale.desktop)."
            ;;
    esac
fi

# What is still missing: the LDraw parts library, Blender, or both
lg=.venv/bin/cxscale
missing() {   # missing ldraw|blender: true when doctor can't find it (doctor itself exits 1 when anything is missing)
    local found
    found="$("$lg" doctor --json 2>/dev/null || true)"
    .venv/bin/python -c "import json, sys; sys.exit(0 if json.loads(sys.argv[1])[sys.argv[2]] is None else 1)" "$found" "$1"
}

echo ""
if [ -n "$fetching" ]; then
    # the download started before the install: wait for it, saying how far it is, then unpack it
    said="${CXSCALE_HOME:-$HOME/.cxscale}/ldraw-download/progress.txt"
    while kill -0 "$fetching" 2>/dev/null; do
        line="$(cat "$said" 2>/dev/null || true)"      # "bytes total" (no newline at its end)
        done_b="${line%% *}"; total_b="${line##* }"
        case "$done_b$total_b" in
            ''|*[!0-9]*) ;;
            *) [ "$total_b" -gt 0 ] && printf "\rDownloading the LDraw library: %s of %s MB " "$((done_b / 1048576))" "$((total_b / 1048576))" ;;
        esac
        sleep 1
    done
    printf "\r%60s\r" ""
    wait "$fetching" || echo "The download stopped part way; cxscale setup carries on from where it got to."
    "$lg" setup || true
elif [ "$asked_ldraw" = 0 ] && missing ldraw; then
    echo "CXscale needs the LDraw parts library (the shapes of every brick part)."
    if ask "Download it now into ~/.cxscale/ldraw? It is a large download, done once."; then
        "$lg" setup || true
    else
        echo "  Later: open CXscale and press Download the LDraw library, or run: $lg setup"
    fi
fi

if missing blender; then
    echo ""
    echo "CXscale needs Blender 4.0 or later (free) to repair the parts' meshes. It is not installed, or not where CXscale looks."
    case "$(uname -s)" in
        Darwin)
            if command -v brew >/dev/null 2>&1 && ask "Install it now with Homebrew (brew install --cask blender)?"; then
                brew install --cask blender || echo "  Homebrew couldn't install it: get it from https://www.blender.org/download/"
            else
                echo "  Get it from https://www.blender.org/download/ (drag it into Applications), or: brew install --cask blender"
            fi
            ;;
        *)
            if [ "$(uname -m)" = "x86_64" ] && ask "Download Blender into CXscale's folder now (about 350 MB from blender.org; nothing installed on the system, no sudo)?"; then
                "$lg" setup --blender >/dev/null || echo "  That didn't work: one of the ways below does."
            fi
            if missing blender; then
            echo "  Any one of these works:"
            echo "    $lg setup --blender      (downloads it into CXscale's folder)"
            echo "    sudo snap install blender --classic"
            echo "    flatpak install flathub org.blender.Blender"
            echo "    sudo apt install blender     (Ubuntu 24.04 or newer: older ones have a Blender older than 4.0)"
            echo "    or download it from https://www.blender.org/download/"
            fi
            ;;
    esac
    echo "  If it is somewhere else, set BLENDER=/path/to/blender (or blender_path in ~/.cxscale/settings.json)."
fi

echo ""
"$lg" doctor || true
echo ""
if missing ldraw || missing blender; then
    echo "Almost there. Once LDraw and Blender are found, run ./setup.sh again (or open CXscale: its Parts library page"
    echo "has a button for each)."
else
    echo "All set."
fi
if [ "$launcher" = 1 ]; then where="from your applications, or with ./CXscale.sh"; else where="with ./CXscale.sh"; fi
echo "Open CXscale $where. To quit it: $lg stop"
if ask "Open CXscale now?"; then
    ./CXscale.sh
fi
