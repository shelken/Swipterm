import os
import re
from pathlib import Path

repo = os.environ["SWIPTERMKIT_REPO"].removesuffix("/")
version = os.environ["SWIPTERMKIT_VERSION"]
bundle = os.environ["BUNDLE_ID"]
display = os.environ["DISPLAY_NAME"]
original = "io.nekohasekai.swipterm"

if not re.fullmatch(r"https://[\w.-]+(?::[0-9]+)?(?:/[\w.-]+)+", repo):
    raise SystemExit("Expected an HTTPS repository URL")
if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?", version):
    raise SystemExit("Expected a SwiftPM version such as 0.2.2026123101")
if not re.fullmatch(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", bundle) or bundle.lower() in (
    original, original + ".darwin-worker"
):
    raise SystemExit("Expected a separate test bundle ID")
if not display.strip() or not display.isprintable() or any(c in display for c in '"\\$'):
    raise SystemExit("Invalid display name for Xcode build settings")

project = Path("Swipterm.xcodeproj")
pbx = project / "project.pbxproj"
text = pbx.read_text()
text, count = re.subn(
    r'(XCRemoteSwiftPackageReference "SwiptermKit" \*/ = \{\s+isa = XCRemoteSwiftPackageReference;\s+)'
    r'repositoryURL = "[^"]+";\s+requirement = \{[^}]+\};',
    rf'\g<1>repositoryURL = "{repo}";\n\t\t\trequirement = {{\n'
    rf'\t\t\t\tkind = exactVersion;\n\t\t\t\tversion = {version};\n\t\t\t}};',
    text,
)
if count != 1:
    raise SystemExit("Expected one SwiptermKit package reference")


def replace(text, old, new, count):
    if text.count(new) == count:
        return text
    if text.count(old) != count:
        raise SystemExit(f"Expected {count} occurrences of {old}")
    return text.replace(old, new)


for suffix in ("", ".darwin-worker"):
    old = f'"{original}{suffix}"' if suffix else original
    text = replace(text, f"PRODUCT_BUNDLE_IDENTIFIER = {old};",
                   f'PRODUCT_BUNDLE_IDENTIFIER = "{bundle}{suffix}";', 2)
text = replace(text, "INFOPLIST_KEY_CFBundleDisplayName = Swipterm;",
               f'INFOPLIST_KEY_CFBundleDisplayName = "{display}";', 4)
pbx.write_text(text)

# The preprocessed plist must retain the certificate callback scheme and session UTI.
for path, prefix in (("Swipterm/Info.plist", ""),
                     ("Swipterm/Sideload.entitlements", "group."),
                     ("DarwinWorker/DarwinWorker.entitlements", "group.")):
    file = Path(path)
    file.write_text(replace(file.read_text(), f"<string>{prefix}{original}</string>",
                            f"<string>{prefix}{bundle}</string>", 1))

signing = Path("Swipterm/Shared/AppSigning.swift")
source = replace(signing.read_text(),
                 f'private static let baseAppGroupIdentifier = "group.{original}"',
                 f'private static let baseAppGroupIdentifier = "group.{bundle}"', 1)
source = replace(source, "let accessible = appGroups.compactMap { identifier in",
                 f'let production = "group.{original}"' + r"""
            let productionTeam = teamIdentifier.map { "\(production).\($0)" }
            let defaults = [baseAppGroupIdentifier, teamIdentifier.map { "\(baseAppGroupIdentifier).\($0)" }]
            let allowed = appGroups.filter { identifier in
                if identifier == production || identifier == productionTeam { return false }
                return defaults.contains(identifier) || !identifier.hasPrefix(production + ".")
            }
            let accessible = allowed.compactMap { identifier in""", 1)
source = replace(source, r"""let shared = accessible.filter { workerAppGroups.contains($0.identifier) }
            let candidates = shared.isEmpty ? accessible : shared
            let defaults = [baseAppGroupIdentifier, teamIdentifier.map { "\(baseAppGroupIdentifier).\($0)" }]
            let ordered = candidates.filter { defaults.contains($0.identifier) } + candidates.filter { !defaults.contains($0.identifier) }""",
                 """let preferred = accessible.filter { defaults.contains($0.identifier) }
            let candidates = preferred.isEmpty ? accessible : preferred
            let shared = candidates.filter { workerAppGroups.contains($0.identifier) }
            let ordered = shared.isEmpty ? candidates : shared""", 1)
signing.write_text(source)

(project / "project.xcworkspace/xcshareddata/swiftpm/Package.resolved").unlink(missing_ok=True)
