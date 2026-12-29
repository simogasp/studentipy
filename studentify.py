#!/usr/bin/env python3

# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at http://mozilla.org/MPL/2.0/.

""" Studentify code for practical work.
"""

# pylint configuration
# pylint: disable=bad-whitespace, line-too-long, multiple-imports, multiple-statements

# useful imports

import argparse
import logging
import os
import shutil
import sys
import tempfile
from collections import namedtuple
from collections.abc import Callable
from functools import partial, reduce
from typing import Any, Final

logger = logging.getLogger(__name__)

STUDENTIPY_VERSION : Final[str] = '1.0'

TOKEN_TYPES : Final = {'delete': '!!', 'comment': '??', 'replace': '++', 'student': '::'}
LangInfo = namedtuple('LangInfo', 'name, extensions, comment_symbol, tokens')
SUPP_LANG  = [
    LangInfo('c/c++', ['.c', '.cpp', '.h', '.hpp', '.cc', '.cxx'], '//', {}),
    LangInfo('matlab', ['.m'], '%', {}),
    LangInfo('javascript', ['.js'], '//', {}),
    LangInfo('python', ['.py'], '#', {}),
    LangInfo('java', ['.java'], '//', {})]


# generate tokens for one language
def generate_tokens(comment_symbol : str, types : dict):
    """ Generate all types of tokens for one comment symbol.
    """
    return {k: [
        comment_symbol + v,  # inline token
        comment_symbol + '<' + v,  # start block token
        comment_symbol + '>' + v  # end block token
    ] for k, v in types.items()}


# generate tokens of all languages
TEMP = list(SUPP_LANG)
SUPP_LANG = [LangInfo(l.name, l.extensions, l.comment_symbol,
                      generate_tokens(l.comment_symbol, TOKEN_TYPES)) for l in TEMP]


def studentify_main(arguments):
    """ Studentify the files given in arguments.

        arguments is a namespace containing at least the following variables
            func: (function) this very function
            input: ([string]) the files/folder to studentify
            output: (None or string) the output file/folder

        all other variables in the namespace (for new features)
        are going to be stored en the "flags" dictionary.

        we have 3 basic cases depending on the output variable:
        None   -> Modify files and/or folders in place
        file   -> Input must contain only one file
        folder -> Copy inputs in this folder
    """
    out_path = arguments.output
    in_paths = arguments.input
    # flags is the dictionary containing all other flags
    flags = {k: v for k, v in arguments.__dict__.items() if k not in ['func', 'input', 'output']}

    if out_path is None:
        if not flags['noBackup']:
            backup_path = os.path.abspath("studentify_backup")
            logger.debug(f"backing up files in: {backup_path}")
            os.makedirs(backup_path)
            for i in in_paths:
                if os.path.isfile(i):
                    shutil.copy(i, backup_path)
                else:
                    shutil.copytree(i, os.path.join(backup_path, os.path.basename(i)))
            logger.debug("backup done.")
            logger.info("Backup created. Use --noBackup to skip it.")
        for i in in_paths:
            is_file = os.path.isfile(i)
            studentify_one(i, i, is_file, flags)
    elif len(in_paths) == 1:
        if not arguments.force:
            try:
                check_path(out_path, False)
            except argparse.ArgumentTypeError as inst:
                logger.error(f"{inst}. Use --force to overwrite the file.")
                sys.exit(1)
        is_file = os.path.isfile(out_path) if os.path.exists(out_path) else os.path.isfile(in_paths[0])
        studentify_one(in_paths[0], out_path, is_file, flags)
    else:
        if not arguments.force:
            try:
                check_path(out_path, False)
            except argparse.ArgumentTypeError as inst:
                logger.error(f"{inst}. Use --force to overwrite the directory.")
                sys.exit(1)
        studentify_multiple(in_paths, out_path, flags)


def studentify_one(input_path : str, output_path : str, output_is_file : bool, flags : dict):
    """ Studentify the only file or folder given in input_path.
    """
    input_path = os.path.abspath(input_path)
    output_path = os.path.abspath(output_path)
    # if we studentify in place
    if input_path == output_path:
        if os.path.isfile(input_path):
            assert output_is_file, f"{output_path} is actually an existing file"
            logger.debug(f"{input_path} -> {input_path}")
            process_file(input_path, flags)
        if os.path.isdir(input_path):
            assert not output_is_file, f"{output_path} is actually an existing directory"
            lst = os.listdir(input_path)
            input_paths = [os.path.join(input_path, i) for i in lst]
            studentify_multiple(input_paths, output_path, flags)
    # if the input is a file, it depends on if output is a file also
    elif os.path.isfile(input_path):
        if output_is_file:
            output_dir = os.path.dirname(output_path)
            if not os.path.exists(output_dir):
                os.makedirs(output_dir)
            shutil.copy(input_path, output_path)
            logger.debug(f"{input_path} -> {output_path}")
            process_file(output_path, flags)
        else:
            output_file = os.path.join(output_path, os.path.basename(input_path))
            studentify_one(input_path, output_file, True, flags)
    # else the input is a folder
    else:
        assert not output_is_file
        lst = os.listdir(input_path)
        input_paths = [os.path.join(input_path, i) for i in lst]
        newoutput_dir = os.path.join(output_path, os.path.basename(input_path))
        studentify_multiple(input_paths, newoutput_dir, flags)


def studentify_multiple(input_paths : list[str], output_dir : str, flags : dict):
    """ Studentify every input given in argument to the output directory.
    """
    for i in input_paths:
        studentify_one(i, output_dir, False, flags)


def process_file(file_path : str, flags : dict):
    """ Process a file to remove lines containing some token.

    file_path must be an absolute path.

    1. Check if file is to be processed (matching filtypes in SUPP_LANG)
    2. Open a temporary file
    3. Process each line and write result in temporary file
    4. Rename temporary file into original file
    """
    assert os.path.isabs(file_path), "use an absolute path instead: " + file_path
    _, ext = os.path.splitext(file_path)
    file_lang = [lang for lang in SUPP_LANG if ext in lang.extensions]
    if not file_lang:
        logger.debug(f"No supported language found for file {file_path}")
    else:
        lang = file_lang[0]
        # open a temporary file
        with open(file_path, 'r+') as original_file, tempfile.NamedTemporaryFile(mode='w', delete=False) as temp_file:
            temp_path = temp_file.name
            in_block = {'delete': False, 'comment': False, 'replace': False, 'student': False}
            # process each line of the file
            for line in original_file:
                new_line, in_block = process_line(line, lang, in_block, flags)
                temp_file.write(new_line)
        # rename temp file into original
        shutil.copystat(file_path, temp_path)
        shutil.move(temp_path, file_path)


def process_line(line : str, lang, in_block: dict, flags: dict) -> tuple[str, dict]:
    """ Search for the tokens in the line.
    """
    replacement_line = "\n" if not flags['noBlankLine'] else ""
    delete_line = partial(replace_by, replacement_line)
    clean = flags['clean']

    # process a potential delete block structure
    tokens = lang.tokens['delete']
    processing_functions = {
        'f_inline': partial(remove_end, tokens[0]) if clean else delete_line,
        'f_start_block': partial(remove_end, tokens[1]) if clean else delete_line,
        'f_in_block': identity if clean else delete_line,
        'f_end_block': partial(remove_end, tokens[2]) if clean else delete_line}
    new_line, in_block['delete'], modified = process_block_structure(
        line, in_block['delete'], tokens, processing_functions)

    # process a potential comment bloc structure
    if not modified:
        tokens = lang.tokens['comment']
        comment_symbol = lang.comment_symbol
        processing_functions = {
            'f_inline': partial(remove_end, tokens[0]) if clean else partial(add_start_and_remove_end, comment_symbol,
                                                                             tokens[0]),
            'f_start_block': partial(remove_end, tokens[1]) if clean else partial(add_start_and_remove_end,
                                                                                  comment_symbol, tokens[1]),
            'f_in_block': identity if clean else partial(add_start, comment_symbol),
            'f_end_block': partial(remove_end, tokens[2]) if clean else partial(add_start_and_remove_end,
                                                                                comment_symbol, tokens[2])}
        new_line, in_block['comment'], modified = process_block_structure(
            line, in_block['comment'], tokens, processing_functions)

    # process a potential replace bloc structure
    if not modified:
        tokens = lang.tokens['replace']
        comment_symbol = lang.comment_symbol
        processing_functions = {
            'f_inline': partial(remove_end, tokens[0]) if clean else partial(after_token, True, True, tokens[0]),
            'f_start_block': partial(remove_end, tokens[1]) if clean else partial(after_token, True, True, tokens[1]),
            'f_in_block': partial(remove_end, tokens[0]) if clean else partial(after_token, True, True, tokens[0]),
            'f_end_block': partial(remove_end, tokens[2]) if clean else partial(after_token, True, True, tokens[2]), }
        new_line, in_block['replace'], modified = process_block_structure(
            line, in_block['replace'], tokens, processing_functions)

    # process a potential student bloc structure
    if not modified:
        tokens = lang.tokens['student']
        processing_functions = {
            'f_inline': delete_line if clean else partial(remove_end, tokens[0]),
            'f_start_block': delete_line if clean else partial(remove_end, tokens[1]),
            'f_in_block': delete_line if clean else identity,
            'f_end_block': delete_line if clean else partial(remove_end, tokens[2])}
        new_line, in_block['student'], modified = process_block_structure(
            line, in_block['student'], tokens, processing_functions)

    return new_line, in_block


def process_block_structure(line : str, in_block: bool, tokens: list[str], processing_functions: dict) -> tuple[str, bool, bool]:
    """ Process a line in block (delete block, comment block, ...).
    inputs:
        line:           # the line to be processed
        in_block:       # global knowledge if current line is inside a block
        tokens:         # the tokens to detect [inlineToken, start_token, end_token]
        processing_functions:
            f_inline,      # function transforming the line in inlineToken is detected
            f_start_block, # function transforming the line at the start of a block
            f_in_block,    # function transforming the line inside a block
            f_end_block):  # function transforming the line at the end of a block
    returns: new_line, in_block, modified
    """
    inline = tokens[0] in str(line)
    start_block = tokens[1] in str(line)
    end_block = tokens[2] in str(line)
    modified = True
    new_line = line

    if in_block:
        if end_block:
            new_line = processing_functions['f_end_block'](line)
            in_block = False
        else:
            new_line = processing_functions['f_in_block'](line)
    elif start_block:
        new_line = processing_functions['f_start_block'](line)
        in_block = True
    elif inline:
        new_line = processing_functions['f_inline'](line)
    else:
        modified = False

    return new_line, in_block, modified


def indent_chars(line : str) -> str:
    """ Retrieve the indentation part of a line.
    """
    nb_indent_chars = len(line) - len(line.lstrip())
    return line[0:nb_indent_chars]


def replace_by(replacement : str, *dummy) -> str:
    """ Just return replacement.
    """
    return replacement


def after_token(keep_indent : bool, lstripped : bool, token : str, line : str) -> str:
    """ Return the part of a line after a token.
    The token must be present to not raise an error.
    """
    new_line = line.split(token, 1)[1]
    if lstripped:
        new_line = new_line.lstrip()
    if keep_indent:
        new_line = indent_chars(line) + new_line.lstrip()
    return new_line


def remove_end(token : str, line : str) -> str:
    """ Remove everything starting from the token.
    """
    return line.split(token)[0].rstrip() + '\n'


def add_start(token : str, line : str) -> str:
    """ Add the token at the start of the line with a space.
    """
    return token + ' ' + line


def add_start_and_remove_end(start_token : str, end_token : str, line : str) -> str:
    """ Combine add_start and remove_end functions.
    """
    return add_start(start_token, remove_end(end_token, line))


def compose(*functions: Callable) -> Callable:
    """ Compose multiple functions.
    """
    # pylint: disable=undefined-variable
    return reduce(lambda f, g: lambda x: f(g(x)), functions, lambda x: x)


def identity(x : Any) -> Any :
    """ Return input.
    """
    # pylint: disable=invalid-name
    return x


def check_path(path : str, should_exist : bool) -> str:
    """ Check that a path (file or folder) exists or not and return it.
    """
    path = os.path.normpath(path)
    if should_exist != os.path.exists(path):
        msg = "path " + ("does not" if should_exist else "already") + " exist: " + path
        raise argparse.ArgumentTypeError(msg)
    return path


# arguments configuration
parser = argparse.ArgumentParser()
parser.set_defaults(func=studentify_main)
parser.add_argument('-v', '--version', action='version', version=STUDENTIPY_VERSION)
parser.add_argument('input', type=partial(check_path, should_exist=True), nargs='+',
                    help='file or folder to studentify')
parser.add_argument('-o', '--output',
                    help='output file or folder (if input is a folder or contains more than 1 file, this must be a '
                         'folder)')
parser.add_argument('-f', '--force', action='store_true',
                    help='allow overwriting output file or folder')
verbosity = parser.add_mutually_exclusive_group()
verbosity.add_argument('-d', '--debug', action='store_const', dest='log_level', const=logging.DEBUG,
                       help='show backup and file processing details')
verbosity.add_argument('-q', '--quiet', action='store_const', dest='log_level', const=logging.WARNING,
                       help='show only warnings and errors')
parser.set_defaults(log_level=logging.INFO)
parser.add_argument('--noBlankLine', action='store_true',
                    help='remove lines instead of keeping empty lines')
parser.add_argument('--noBackup', action='store_true',
                    help='do not create backup when studentifying in place')
parser.add_argument('--clean', action='store_true',
                    help='create clean version of the file')

if __name__ == '__main__':
    args = parser.parse_args()
    logging.basicConfig(level=args.log_level, format='%(message)s')
    args.func(args)
