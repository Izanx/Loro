# Sourced by the scripts: where a cached environment lives. ~/.cache/loro-NAME, or, while it does not
# exist, the one made before the rename to Loro, so nobody has to build the environments again.
cache_dir() {
    if [ -d "$HOME/.cache/loro-$1" ] || [ ! -d "$HOME/.cache/voxnode-$1" ]; then  # compat: old name
        echo "$HOME/.cache/loro-$1"
    else
        echo "$HOME/.cache/voxnode-$1"  # compat: environment made before the rename
    fi
}
