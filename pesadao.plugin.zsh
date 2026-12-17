[[ -o interactive ]] || return 0

zmodload zsh/datetime || return 0
zmodload zsh/system || return 0

typeset -g _pesadao_dir=${${(%):-%x}:A:h}
typeset -g _pesadao_config=${_pesadao_config-} _pesadao_task=${_pesadao_task-}
typeset -g _pesadao_started=${_pesadao_started-} _pesadao_timer_fd=${_pesadao_timer_fd-}

_pesadao_enabled() {
    local state=${XDG_STATE_HOME:-$HOME/.local/state}/pesadao
    if [[ $1 == sound ]]; then
        [[ -f "$state/sound.on" ]]
    else
        [[ ! -f "$state/$1.off" ]]
    fi
}

_pesadao_set_mode() {
    local setting=$1 mode=$2 stored_mode=off
    local state=${XDG_STATE_HOME:-$HOME/.local/state}/pesadao
    [[ $setting == sound ]] && stored_mode=on
    local flag="$state/$setting.$stored_mode"

    if [[ $mode == $stored_mode ]]; then
        command mkdir -p -- "$state" && command touch -- "$flag"
    else
        command rm -f -- "$flag"
    fi
}

_pesadao_preset_file() {
    case $1 in
        default) REPLY="$_pesadao_dir/assets/alert.wav" ;;
        original|remix)
            local bundled="$_pesadao_dir/assets/$1.wav"
            REPLY="${XDG_DATA_HOME:-$HOME/.local/share}/pesadao/sounds/$1.wav"
            if [[ ! -f $REPLY || ! -r $REPLY ]] && [[ -f $bundled && -r $bundled ]]; then
                REPLY=$bundled
            fi
            ;;
        *) return 2 ;;
    esac
    REPLY=${REPLY:a}
}

_pesadao_sound_preset() {
    local preset preference=${XDG_STATE_HOME:-$HOME/.local/state}/pesadao/sound.preset
    if [[ -f $preference && -r $preference ]] && IFS= read -r preset < "$preference" &&
        _pesadao_preset_file "$preset" && [[ -f $REPLY && -r $REPLY ]]; then
        REPLY=$preset
    elif [[ -f "$_pesadao_dir/assets/original.wav" && -r "$_pesadao_dir/assets/original.wav" ]]; then
        REPLY=original
    else
        REPLY=default
    fi
}

_pesadao_sound_file() {
    if [[ -n ${PESADAO_SOUND_FILE:-} ]]; then
        REPLY=${PESADAO_SOUND_FILE:a}
    else
        _pesadao_sound_preset
        _pesadao_preset_file "$REPLY"
    fi
}

_pesadao_require_preset() {
    if ! _pesadao_preset_file "$1"; then
        print -u2 -r -- "[pesadao] Unknown sound preset: $1"
        return 2
    fi
    if [[ ! -f $REPLY || ! -r $REPLY ]]; then
        print -u2 -r -- "[pesadao] Install the $1 preset at $REPLY"
        return 1
    fi
}

_pesadao_list_sounds() {
    local REPLY preset selected availability
    _pesadao_sound_preset
    selected=$REPLY
    for preset in default original remix; do
        _pesadao_preset_file "$preset"
        if [[ $preset == $selected ]]; then
            availability=selected
        elif [[ -f $REPLY && -r $REPLY ]]; then
            availability=available
        else
            availability='not installed'
        fi
        print -r -- "$preset · $availability"
    done
    if [[ -n ${PESADAO_SOUND_FILE:-} ]]; then
        print -r -- 'PESADAO_SOUND_FILE overrides the selected preset.'
    fi
}

_pesadao_use_sound() {
    local REPLY temporary state=${XDG_STATE_HOME:-$HOME/.local/state}/pesadao
    _pesadao_require_preset "$1" || return $?
    command mkdir -p -- "$state" || return 1
    temporary=$(command mktemp "$state/sound.preset.XXXXXXXX") || return 1
    if print -r -- "$1" > "$temporary" && command mv -f -- "$temporary" "$state/sound.preset"; then
        _pesadao_status
    else
        command rm -f -- "$temporary"
        return 1
    fi
}

_pesadao_find_config() {
    local dir=$PWD
    while true; do
        if [[ -f "$dir/pesadao.json" ]]; then
            REPLY="$dir/pesadao.json"
            return 0
        fi
        [[ $dir == / || -e "$dir/.git" ]] && return 1
        dir=${dir:h}
    done
}

_pesadao_close_timer() {
    if [[ -n $_pesadao_timer_fd ]]; then
        exec {_pesadao_timer_fd}>&-
        _pesadao_timer_fd=''
    fi
}

_pesadao_preexec() {
    emulate -L zsh
    local REPLY selection entered=${1:-$2}
    _pesadao_enabled plugin || return 0
    _pesadao_find_config || return 0
    (( $+commands[python3] )) || return 0

    local -a words=( ${(z)entered} )
    (( $#words )) || return 0
    [[ ${(Q)words[1]} == pesadao ]] && return 0
    case $words[-1] in
        '&'|'&!'|'&|') return 0 ;;
    esac

    selection=$(command python3 "$_pesadao_dir/pesadao.py" match "$REPLY" "$entered" 2>/dev/null) || return 0
    [[ -n $selection ]] || return 0

    local -a match_fields=( "${(@f)selection}" )
    _pesadao_config=$REPLY
    _pesadao_task=$match_fields[1]
    _pesadao_started=$EPOCHREALTIME

    if (( $#match_fields == 3 )); then
        local visual=off sound_file=''
        if _pesadao_enabled alert; then
            visual=on
        fi
        if _pesadao_enabled sound; then
            _pesadao_sound_file
            sound_file=$REPLY
        fi
        [[ $visual == on || -n $sound_file ]] || return 0

        local timer_pipe
        if exec {timer_pipe}> >(
            exec python3 "$_pesadao_dir/pesadao.py" warn "$_pesadao_task" \
                "$match_fields[2]" "$match_fields[3]" "$_pesadao_started" \
                "$visual" "$sound_file" 2>/dev/null
        ); then
            # A child command must not keep the pipe open after precmd closes it.
            sysopen -w -o cloexec -u _pesadao_timer_fd "/dev/fd/$timer_pipe" 2>/dev/null || _pesadao_timer_fd=''
            exec {timer_pipe}>&-
        fi
    fi
    return 0
}

_pesadao_precmd() {
    local status_code=$? finished=$EPOCHREALTIME
    emulate -L zsh
    _pesadao_close_timer
    if [[ -n $_pesadao_task ]]; then
        command python3 "$_pesadao_dir/pesadao.py" record "$_pesadao_config" \
            "$_pesadao_task" "$_pesadao_started" "$finished" "$status_code" 2>/dev/null
        _pesadao_task=''
    fi
    return 0
}

_pesadao_status() {
    local setting label mode REPLY
    for setting in plugin alert sound; do
        case $setting in
            plugin) label='Plugin' ;;
            alert) label='Terminal alert' ;;
            sound) label='Sound' ;;
        esac
        if _pesadao_enabled "$setting"; then mode=on; else mode=off; fi
        print -r -- "$label · $mode"
    done
    if _pesadao_find_config; then
        print -r -- "Project config · $REPLY"
    else
        print -r -- 'Project config · no pesadao.json found'
    fi
    _pesadao_sound_preset
    print -r -- "Sound preset · $REPLY"
    _pesadao_sound_file
    print -r -- "Sound file · $REPLY"
}

_pesadao_help() {
    printf '%s\n' 'Usage: pesadao <command>' \
        '  report [task]   Show project metrics' \
        '  status          Show current settings' \
        '  on / off        Enable or pause monitoring' \
        '  alert on|off    Enable or disable terminal alerts' \
        '  sound on|off    Enable or disable audio alerts' \
        '  sound [list]    Show sound presets' \
        '  sound use PRESET  Select default, original, or remix' \
        '  test [sound [PRESET]]  Print ASCII art or preview a sound'
}

pesadao() {
    emulate -L zsh
    local REPLY
    case ${1:-help} in
        help|-h|--help)
            _pesadao_help
            ;;
        status)
            if (( $# != 1 )); then _pesadao_help >&2; return 2; fi
            _pesadao_status
            ;;
        on|off)
            if (( $# != 1 )); then _pesadao_help >&2; return 2; fi
            _pesadao_set_mode plugin "$1" && _pesadao_status
            ;;
        alert)
            if (( $# != 2 )) || [[ $2 != on && $2 != off ]]; then
                _pesadao_help >&2
                return 2
            fi
            _pesadao_set_mode "$1" "$2" && _pesadao_status
            ;;
        sound)
            if (( $# == 2 )) && [[ $2 == on || $2 == off ]]; then
                _pesadao_set_mode sound "$2" && _pesadao_status
            elif (( $# <= 2 )) && [[ ${2-list} == list ]]; then
                _pesadao_list_sounds
            elif (( $# == 3 )) && [[ $2 == use ]]; then
                _pesadao_use_sound "$3"
            else
                _pesadao_help >&2
                return 2
            fi
            ;;
        test)
            if (( $# == 1 )); then
                command cat -- "$_pesadao_dir/assets/ascii-art.txt"
            elif (( $# <= 3 )) && [[ $2 == sound ]]; then
                if (( ! $+commands[python3] )); then
                    print -u2 -r -- '[pesadao] The sound test requires Python 3.'
                    return 1
                fi
                if (( $# == 3 )); then
                    _pesadao_require_preset "$3" || return $?
                else
                    _pesadao_sound_file
                fi
                command python3 "$_pesadao_dir/pesadao.py" play "$REPLY"
            else
                _pesadao_help >&2
                return 2
            fi
            ;;
        report)
            if (( $# > 2 )); then
                print -u2 -r -- 'Usage: pesadao report [task]'
                return 2
            fi
            if ! _pesadao_find_config; then
                print -u2 -r -- '[pesadao] No pesadao.json found in this project.'
                return 1
            fi
            if (( ! $+commands[python3] )); then
                print -u2 -r -- '[pesadao] Reports require Python 3.'
                return 1
            fi
            shift
            command python3 "$_pesadao_dir/pesadao.py" report "$REPLY" "$@"
            ;;
        *)
            _pesadao_help >&2
            return 2
            ;;
    esac
}

autoload -Uz add-zsh-hook
add-zsh-hook preexec _pesadao_preexec
add-zsh-hook precmd _pesadao_precmd
add-zsh-hook zshexit _pesadao_close_timer
