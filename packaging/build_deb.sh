#!/bin/sh
set -eu

if [ "$#" -ne 3 ]; then
    echo "Usage: $0 VERSION EXECUTABLE OUTPUT_DIRECTORY" >&2
    exit 2
fi

version=$1
executable=$2
output_dir=$3
package_root="$output_dir/deb-root"
package_name="rdna2-vulkan-translator_${version}_amd64.deb"

case "$version" in
    *[!A-Za-z0-9.+~_-]* | "")
        echo "Invalid Debian package version: $version" >&2
        exit 2
        ;;
esac
if [ ! -f "$executable" ]; then
    echo "Executable not found: $executable" >&2
    exit 1
fi

install -d "$output_dir"
install -d "$package_root/DEBIAN" "$package_root/usr/bin" "$package_root/usr/share/applications"
install -m 0755 "$executable" "$package_root/usr/bin/rdna2-vulkan-translator"
install -m 0644 packaging/rdna2-vulkan-translator.desktop \
    "$package_root/usr/share/applications/rdna2-vulkan-translator.desktop"
cat >"$package_root/DEBIAN/control" <<EOF
Package: rdna2-vulkan-translator
Version: $version
Section: devel
Priority: optional
Architecture: amd64
Depends: libc6 (>= 2.35)
Maintainer: Zarcan007
Description: AMD RDNA 2 assembly to Vulkan shader workbench
 Desktop application for translating a documented RDNA 2 ALU subset to GLSL.
EOF

dpkg-deb --build --root-owner-group "$package_root" "$output_dir/$package_name"
