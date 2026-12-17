#!/usr/bin/env zsh

emulate -LR zsh
setopt errexit

plugin_dir=${0:A:h}
plugin_file="$plugin_dir/pesadao.plugin.zsh"

if (( $# > 1 )); then
    print -u2 -r -- 'Usage: ./install.sh [--oh-my-zsh]'
    exit 2
fi

case ${1:-} in
    --oh-my-zsh)
        plugins_dir=${ZSH_CUSTOM:-${ZSH:-$HOME/.oh-my-zsh}/custom}/plugins
        destination="$plugins_dir/pesadao"
        command mkdir -p -- "$plugins_dir"
        if [[ -L $destination && ${destination:A} == "$plugin_dir" ]]; then
            print -r -- "Pesadao is already linked at $destination"
        elif [[ -e $destination || -L $destination ]]; then
            print -u2 -r -- "$destination already exists. Check it before installing."
            exit 1
        else
            command ln -s -- "$plugin_dir" "$destination"
            print -r -- "Pesadao linked at $destination"
        fi
        print -r -- 'Add pesadao to the Oh My Zsh plugins=(...) list and open a new terminal.'
        ;;
    '')
        rc_file=${ZDOTDIR:-$HOME}/.zshrc
        source_line="source ${(q)plugin_file}"
        if [[ -f $rc_file ]] && command grep -Fqx -- "$source_line" "$rc_file"; then
            print -r -- "Pesadao is already configured in $rc_file"
        else
            command mkdir -p -- "${rc_file:h}"
            printf '\n# Pesadao Zsh Plugin\n%s\n' "$source_line" >> "$rc_file"
            print -r -- "Pesadao configured in $rc_file. Open a new terminal."
        fi
        ;;
    -h|--help)
        print -r -- 'Usage: ./install.sh [--oh-my-zsh]'
        ;;
    *)
        print -u2 -r -- 'Usage: ./install.sh [--oh-my-zsh]'
        exit 2
        ;;
esac
