#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
st2plcopen — Convert IEC 61131-3 Structured Text source files to PLCopen XML.

Scans a source directory for .st files, parses FUNCTION_BLOCK, PROGRAM,
INTERFACE, TYPE (enum/struct), and VAR_GLOBAL declarations, and produces a
single PLCopen TC6.0200 XML file compatible with EcoStruxure Machine Expert
(Schneider Electric / CODESYS-based tools).

Usage:
    python st2plcopen.py --src ./src --out project.xml
    python st2plcopen.py --src ./src --project MyApp --author Alice --company Acme

Format:
    PLCopen TC6.0200 with 3S/CODESYS extensions for:
      - OOP (EXTENDS, IMPLEMENTS via pouinheritance)
      - Methods (data name=".../method")
      - Interfaces (data name=".../interface" in resource addData)
      - Object IDs (deterministic UUIDs, stable across runs)
      - ProjectStructure (folder tree in IDE)

Tested with:
    EcoStruxure Machine Expert V2.x (Schneider Electric)
    Target: Modicon M258 / TM258

GitHub: https://github.com/your-username/st2plcopen
"""

import argparse
import os
import re
import sys
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

__version__ = '1.0.0'

# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

NS_3S      = 'http://www.3s-software.com/plcopenxml'
NS_PLCOPEN = 'http://www.plcopen.org/xml/tc6_0200'
NS_XHTML   = 'http://www.w3.org/1999/xhtml'

BUILTIN_TYPES = {
    'BOOL', 'BYTE', 'WORD', 'DWORD', 'LWORD',
    'SINT', 'USINT', 'INT', 'UINT', 'DINT', 'UDINT', 'LINT', 'ULINT',
    'REAL', 'LREAL', 'TIME', 'DATE', 'STRING', 'WSTRING',
}

# ─────────────────────────────────────────────────────────────────────────────
# Deterministic ObjectId generation (stable across runs)
# ─────────────────────────────────────────────────────────────────────────────

_UUID_NAMESPACE = uuid.UUID('a1b2c3d4-e5f6-7890-abcd-ef0123456789')

def make_oid(name: str) -> str:
    """Generate a stable UUID from a dotted name (e.g. 'FB_Foo.Configure')."""
    return str(uuid.uuid5(_UUID_NAMESPACE, name))

# ─────────────────────────────────────────────────────────────────────────────
# XML helpers
# ─────────────────────────────────────────────────────────────────────────────

def escape_xml(s: str) -> str:
    return (s.replace('&', '&amp;')
             .replace('<', '&lt;')
             .replace('>', '&gt;')
             .replace('"', '&quot;'))

def st_type_to_xml(type_str: str, indent: str = '') -> str:
    """Convert an IEC 61131-3 type string to a PLCopen XML type element."""
    t = type_str.strip().rstrip(';').strip()

    # POINTER TO xxx
    m = re.match(r'POINTER\s+TO\s+(.+)', t, re.IGNORECASE)
    if m:
        inner = st_type_to_xml(m.group(1).strip(), indent + '    ')
        return (f'{indent}<pointer>\n'
                f'{indent}  <baseType>\n{inner}\n{indent}  </baseType>\n'
                f'{indent}</pointer>')

    # ARRAY[lo..hi] OF xxx
    m = re.match(r'ARRAY\s*\[(\d+)\.\.(\d+)\]\s+OF\s+(.+)', t, re.IGNORECASE)
    if m:
        lo, hi, elem = m.group(1), m.group(2), m.group(3).strip()
        inner = st_type_to_xml(elem, indent + '    ')
        return (f'{indent}<array>\n'
                f'{indent}  <dimension lower="{lo}" upper="{hi}" />\n'
                f'{indent}  <baseType>\n{inner}\n{indent}  </baseType>\n'
                f'{indent}</array>')

    # STRING(n)
    m = re.match(r'STRING\s*\((\w+)\)', t, re.IGNORECASE)
    if m:
        return f'{indent}<string length="{m.group(1)}" />'

    upper = t.upper()
    if upper == 'STRING':
        return f'{indent}<string />'
    if upper in BUILTIN_TYPES:
        return f'{indent}<{upper} />'

    return f'{indent}<derived name="{t}" />'

# ─────────────────────────────────────────────────────────────────────────────
# ST Parsing — variable blocks
# ─────────────────────────────────────────────────────────────────────────────

def parse_var_block(block_text: str) -> list:
    """Parse inside a VAR…END_VAR block.
    Returns [(name, type, init|None, doc|None), …].
    Inline comments (// text) are captured as documentation.
    """
    variables = []
    block_text = re.sub(r'\(\*.*?\*\)', '', block_text, flags=re.DOTALL)

    # Extract inline comments BEFORE stripping them
    # Build a map: line content (stripped) → comment
    inline_docs = {}
    for line in block_text.split('\n'):
        cm = re.search(r'//\s*(.*)', line)
        if cm:
            doc = cm.group(1).strip()
            # Associate with the variable name on that line
            vm = re.match(r'\s*(\w+)\s*:', line)
            if vm:
                inline_docs[vm.group(1)] = doc

    block_text = re.sub(r'//[^\n]*', '', block_text)

    for piece in block_text.split(';'):
        piece = ' '.join(piece.split()).strip()
        if not piece:
            continue
        # Skip bare keywords like CONSTANT, RETAIN, etc.
        if re.match(r'^(CONSTANT|RETAIN|PERSISTENT|NON_RETAIN)$', piece, re.IGNORECASE):
            continue
        if ':=' in piece:
            m = re.match(r'(\w+)\s*:\s*(.+?)\s*:=\s*(.+)$', piece)
            if m:
                name = m.group(1)
                variables.append((name, m.group(2).strip(), m.group(3).strip(),
                                   inline_docs.get(name)))
        else:
            m = re.match(r'(\w+)\s*:\s*(.+)$', piece)
            if m:
                name = m.group(1)
                variables.append((name, m.group(2).strip(), None,
                                   inline_docs.get(name)))
    return variables

# ─────────────────────────────────────────────────────────────────────────────
# ST Parsing — methods
# ─────────────────────────────────────────────────────────────────────────────

def parse_method(text: str) -> dict | None:
    """Parse a METHOD…END_METHOD block."""
    lines = text.split('\n')
    first = lines[0].strip()
    m = re.match(
        r'METHOD\s+(?:(?:PRIVATE|PUBLIC|PROTECTED|INTERNAL|FINAL|ABSTRACT)\s+)*'
        r'(\w+)(?:\s*:\s*(\w+))?', first, re.IGNORECASE)
    if not m:
        return None

    info = {
        'name':        m.group(1),
        'return_type': m.group(2) or None,
        'input_vars':  [], 'output_vars': [], 'inout_vars': [],
        'local_vars':  [], 'body': '',
    }

    inner = '\n'.join(lines[1:])
    inner = re.sub(r'END_METHOD\s*$', '', inner, flags=re.IGNORECASE).strip()

    var_spans = []
    for var_type in ['VAR_INPUT', 'VAR_OUTPUT', 'VAR_IN_OUT', 'VAR']:
        pat = re.compile(rf'(?<!\w){var_type}\s+(.*?)END_VAR',
                         re.IGNORECASE | re.DOTALL)
        for vm in pat.finditer(inner):
            parsed = parse_var_block(vm.group(1))
            if var_type == 'VAR_INPUT':   info['input_vars'].extend(parsed)
            elif var_type == 'VAR_OUTPUT': info['output_vars'].extend(parsed)
            elif var_type == 'VAR_IN_OUT': info['inout_vars'].extend(parsed)
            else:                          info['local_vars'].extend(parsed)
            var_spans.append((vm.start(), vm.end()))

    body = inner
    for start, end in sorted(var_spans, reverse=True):
        body = body[:start] + body[end:]
    info['body'] = body.strip()
    return info


def parse_interface_method(text: str) -> dict | None:
    """Parse a METHOD signature inside an INTERFACE (no body)."""
    lines = text.strip().split('\n')
    first = lines[0].strip()
    m = re.match(
        r'METHOD\s+(?:(?:PRIVATE|PUBLIC|PROTECTED|INTERNAL|FINAL|ABSTRACT)\s+)*'
        r'(\w+)(?:\s*:\s*(\w+))?', first, re.IGNORECASE)
    if not m:
        return None

    info = {
        'name':        m.group(1),
        'return_type': m.group(2) or None,
        'input_vars':  [], 'output_vars': [], 'inout_vars': [],
        'local_vars':  [], 'body': '',
    }

    rest = '\n'.join(lines[1:])
    for var_type in ['VAR_INPUT', 'VAR_OUTPUT', 'VAR_IN_OUT']:
        pat = re.compile(rf'(?<!\w){var_type}\s+(.*?)END_VAR',
                         re.IGNORECASE | re.DOTALL)
        for vm in pat.finditer(rest):
            parsed = parse_var_block(vm.group(1))
            if var_type == 'VAR_INPUT':    info['input_vars'].extend(parsed)
            elif var_type == 'VAR_OUTPUT': info['output_vars'].extend(parsed)
            elif var_type == 'VAR_IN_OUT': info['inout_vars'].extend(parsed)
    return info

# ─────────────────────────────────────────────────────────────────────────────
# File-level classifiers and parsers
# ─────────────────────────────────────────────────────────────────────────────

def classify_file(content: str) -> str:
    """Return 'interface', 'type', 'functionBlock', 'program', or 'gvl'."""
    clean = re.sub(r'\(\*.*?\*\)', '', content, flags=re.DOTALL)
    clean = re.sub(r'//[^\n]*', '', clean)
    if re.search(r'^\s*INTERFACE\s+\w+', clean, re.MULTILINE | re.IGNORECASE):
        return 'interface'
    if re.search(r'^\s*VAR_GLOBAL', clean, re.MULTILINE | re.IGNORECASE):
        return 'gvl'
    if re.search(r'^\s*FUNCTION_BLOCK\s+', clean, re.MULTILINE | re.IGNORECASE):
        return 'functionBlock'
    if re.search(r'^\s*PROGRAM\s+', clean, re.MULTILINE | re.IGNORECASE):
        return 'program'
    if re.search(r'^\s*TYPE\s+\w+', clean, re.MULTILINE | re.IGNORECASE):
        return 'type'
    return 'unknown'


def parse_interface_file(content: str) -> dict:
    """Parse an INTERFACE … END_INTERFACE file."""
    clean = re.sub(r'\(\*.*?\*\)', '', content, flags=re.DOTALL)
    clean = re.sub(r'//[^\n]*', '', clean)
    m = re.search(r'INTERFACE\s+(\w+)', clean, re.IGNORECASE)
    name = m.group(1) if m else 'UNKNOWN'

    methods = []
    method_pat = re.compile(
        r'^METHOD\s+.+?(?=^METHOD\s|\bEND_INTERFACE\b|\Z)',
        re.MULTILINE | re.DOTALL | re.IGNORECASE)
    for mm in method_pat.finditer(clean):
        mi = parse_interface_method(mm.group(0))
        if mi:
            methods.append(mi)

    doc = ''
    m_doc = re.search(r'((?://[^\n]*\n)+)\s*INTERFACE', content)
    if m_doc:
        doc = '\n'.join(l.lstrip('/ ') for l in m_doc.group(1).strip().split('\n'))

    return {'name': name, 'methods': methods, 'doc': doc}


def parse_type_file(content: str) -> list:
    """Parse a file containing one or more TYPE … END_TYPE blocks."""
    clean = re.sub(r'\(\*.*?\*\)', '', content, flags=re.DOTALL)
    types = []

    for m in re.finditer(
        r'TYPE\s+(\w+)\s*:\s*\n?\s*(.*?)END_TYPE',
        clean, re.IGNORECASE | re.DOTALL
    ):
        tname = m.group(1)
        tbody = m.group(2).strip()

        em = re.match(r'\(\s*(.*?)\s*\)\s*;?\s*$', tbody, re.DOTALL)
        if em:
            values = []
            body_no_comments = re.sub(r'//[^\n]*', '', em.group(1))
            for segment in body_no_comments.split(','):
                segment = segment.strip()
                if not segment:
                    continue
                vm = re.match(r'(\w+)\s*(?::=\s*(\d+))?', segment)
                if vm:
                    values.append((vm.group(1), vm.group(2)))
            enum_docs = {}
            for line in content.split('\n'):
                dm = re.match(r'\s*(\w+)\s*(?::=\s*\d+)?\s*,?\s*//\s*(.*)', line)
                if dm:
                    enum_docs[dm.group(1)] = dm.group(2).strip()
            types.append({
                'name': tname, 'kind': 'enum',
                'values': values, 'docs': enum_docs,
            })
            continue

        sm = re.match(r'STRUCT\s+(.*?)END_STRUCT', tbody, re.IGNORECASE | re.DOTALL)
        if sm:
            fields = parse_var_block(sm.group(1))
            types.append({'name': tname, 'kind': 'struct', 'fields': fields})
            continue

    return types


def parse_fb_file(content: str) -> dict:
    """Parse a FUNCTION_BLOCK or PROGRAM file."""
    result = {
        'name': None, 'pou_type': 'functionBlock',
        'extends': None, 'implements': [],
        'const_vars': [], 'local_vars': [],
        'body': '', 'methods': [],
    }

    clean = re.sub(r'\(\*.*?\*\)', '', content, flags=re.DOTALL)

    m = re.search(
        r'FUNCTION_BLOCK\s+(\w+)'
        r'(?:\s+EXTENDS\s+(\w+))?'
        r'(?:\s+IMPLEMENTS\s+([^\n]+))?',
        clean, re.IGNORECASE)
    if m:
        result['name'] = m.group(1)
        result['extends'] = m.group(2)
        if m.group(3):
            result['implements'] = [x.strip() for x in m.group(3).split(',')]

    if result['name'] is None:
        m = re.search(r'^PROGRAM\s+(\w+)', clean, re.IGNORECASE | re.MULTILINE)
        if m:
            result['name'] = m.group(1)
            result['pou_type'] = 'program'

    method_pattern = re.compile(r'^METHOD\s+.+?^END_METHOD',
                                re.MULTILINE | re.DOTALL)
    methods_raw = list(method_pattern.finditer(content))
    fb_body_text = content[:methods_raw[0].start()] if methods_raw else content

    for m in re.finditer(r'VAR\s+CONSTANT\s+(.*?)END_VAR',
                         fb_body_text, re.IGNORECASE | re.DOTALL):
        result['const_vars'] = parse_var_block(m.group(1))

    for m in re.finditer(r'(?<!\w)VAR\b(?!\s+CONSTANT)(?!\s+GLOBAL)\s+(.*?)END_VAR',
                         fb_body_text, re.IGNORECASE | re.DOTALL):
        result['local_vars'] = parse_var_block(m.group(1))

    for m in methods_raw:
        mi = parse_method(m.group(0))
        if mi:
            result['methods'].append(mi)

    if result['pou_type'] == 'program':
        last_endvar = -1
        for m in re.finditer(r'END_VAR', fb_body_text, re.IGNORECASE):
            last_endvar = m.end()
        if last_endvar >= 0:
            body_text = fb_body_text[last_endvar:]
            body_text = re.sub(r'END_PROGRAM\s*$', '', body_text, re.IGNORECASE)
            result['body'] = body_text.strip()

    return result


def parse_gvl_file(content: str, filename: str = 'GVL') -> dict:
    """Parse a GVL file (VAR_GLOBAL … END_VAR).
    Handles VAR_GLOBAL CONSTANT, VAR_GLOBAL RETAIN, etc.
    Extracts block header comments (top of file) as documentation.
    """
    clean = re.sub(r'\(\*.*?\*\)', '', content, flags=re.DOTALL)
    variables = []
    qualified   = '{attribute' in content and 'qualified_only' in content
    is_constant = bool(re.search(r'VAR_GLOBAL\s+CONSTANT', content, re.IGNORECASE))
    gvl_name    = Path(filename).stem   # 'GVL_Config' from 'GVL_Config.st'

    # Extract leading block comment (consecutive // lines before any code)
    header_lines = []
    for line in content.split('\n'):
        stripped = line.strip()
        if stripped.startswith('//'):
            header_lines.append(stripped[2:].rstrip())
        elif stripped == '' or stripped.startswith('{attribute'):
            if header_lines:
                header_lines.append('')  # preserve blank separator
        else:
            break
    # Remove trailing empty lines
    while header_lines and header_lines[-1] == '':
        header_lines.pop()
    file_doc = '\n'.join(header_lines).strip() if header_lines else ''

    for m in re.finditer(
            r'VAR_GLOBAL\s+(?:CONSTANT\s+|RETAIN\s+|PERSISTENT\s+)?(.*?)END_VAR',
            clean, re.IGNORECASE | re.DOTALL):
        variables.extend(parse_var_block(m.group(1)))
    return {'name': gvl_name, 'variables': variables, 'qualified_only': qualified,
            'is_constant': is_constant, 'file_doc': file_doc, 'raw_content': content.strip()}

# ─────────────────────────────────────────────────────────────────────────────
# XML Generation — helpers
# ─────────────────────────────────────────────────────────────────────────────

def xml_vars(variables, tag, indent, constant=False):
    """Generate <localVars>/<inputVars>/… XML block.
    Accepts 3-tuples (name, type, init) or 4-tuples (name, type, init, doc).
    """
    if not variables:
        return ''
    attr = ' constant="true"' if constant else ''
    lines = [f'{indent}<{tag}{attr}>']
    for entry in variables:
        name, type_str, init = entry[0], entry[1], entry[2]
        doc = entry[3] if len(entry) > 3 else None
        lines.append(f'{indent}  <variable name="{name}">')
        lines.append(f'{indent}    <type>')
        lines.append(st_type_to_xml(type_str, indent + '      '))
        lines.append(f'{indent}    </type>')
        if init is not None:
            lines.append(f'{indent}    <initialValue>')
            lines.append(f'{indent}      <simpleValue value="{escape_xml(init)}" />')
            lines.append(f'{indent}    </initialValue>')
        if doc:
            lines.append(f'{indent}    <documentation>')
            lines.append(f'{indent}      <xhtml xmlns="{NS_XHTML}">{escape_xml(doc)}</xhtml>')
            lines.append(f'{indent}    </documentation>')
        lines.append(f'{indent}  </variable>')
    lines.append(f'{indent}</{tag}>')
    return '\n'.join(lines)

def xml_objectid(oid, indent):
    return (f'{indent}<data name="{NS_3S}/objectid" handleUnknown="discard">\n'
            f'{indent}  <ObjectId>{oid}</ObjectId>\n'
            f'{indent}</data>')

def xml_body(code, indent):
    """Wrap ST code in <body><ST><xhtml>…</xhtml></ST></body>."""
    if code:
        esc = escape_xml(code)
        return (f'{indent}<body>\n'
                f'{indent}  <ST>\n'
                f'{indent}    <xhtml xmlns="{NS_XHTML}">{esc}</xhtml>\n'
                f'{indent}  </ST>\n'
                f'{indent}</body>')
    else:
        return (f'{indent}<body>\n'
                f'{indent}  <ST>\n'
                f'{indent}    <xhtml xmlns="{NS_XHTML}" />\n'
                f'{indent}  </ST>\n'
                f'{indent}</body>')

# ─────────────────────────────────────────────────────────────────────────────
# XML Generation — data types
# ─────────────────────────────────────────────────────────────────────────────

def gen_enum_xml(info, indent='              '):
    """Generate <dataType> XML for an enum."""
    name = info['name']
    oid  = make_oid(name)
    lines = [f'{indent}<dataType name="{name}">']
    lines.append(f'{indent}  <baseType>')
    lines.append(f'{indent}    <enum>')
    lines.append(f'{indent}      <values>')
    for vname, vval in info['values']:
        if vval is not None:
            lines.append(f'{indent}        <value name="{vname}" value="{vval}" />')
        else:
            lines.append(f'{indent}        <value name="{vname}" />')
    lines.append(f'{indent}      </values>')
    lines.append(f'{indent}    </enum>')
    lines.append(f'{indent}  </baseType>')
    lines.append(f'{indent}  <addData>')
    if info.get('docs'):
        lines.append(f'{indent}    <data name="{NS_3S}/enumvaluedocumentation" handleUnknown="implementation">')
        lines.append(f'{indent}      <EnumValueDocumentation>')
        for vname, _ in info['values']:
            doc = info['docs'].get(vname, '')
            if doc:
                lines.append(f'{indent}        <EnumValue>')
                lines.append(f'{indent}          <Name>{vname}</Name>')
                lines.append(f'{indent}          <Documentation>')
                lines.append(f'{indent}            <xhtml xmlns="{NS_XHTML}">{escape_xml(doc)}</xhtml>')
                lines.append(f'{indent}          </Documentation>')
                lines.append(f'{indent}        </EnumValue>')
        lines.append(f'{indent}      </EnumValueDocumentation>')
        lines.append(f'{indent}    </data>')
    lines.append(xml_objectid(oid, indent + '    '))
    lines.append(f'{indent}  </addData>')
    lines.append(f'{indent}</dataType>')
    return '\n'.join(lines)


def gen_struct_xml(info, indent='              '):
    """Generate <dataType> XML for a struct."""
    name = info['name']
    oid  = make_oid(name)
    lines = [f'{indent}<dataType name="{name}">']
    lines.append(f'{indent}  <baseType>')
    lines.append(f'{indent}    <struct>')
    for entry in info['fields']:
        fname, ftype, finit = entry[0], entry[1], entry[2]
        lines.append(f'{indent}      <variable name="{fname}">')
        lines.append(f'{indent}        <type>')
        lines.append(st_type_to_xml(ftype, indent + '          '))
        lines.append(f'{indent}        </type>')
        if finit is not None:
            lines.append(f'{indent}        <initialValue>')
            lines.append(f'{indent}          <simpleValue value="{escape_xml(finit)}" />')
            lines.append(f'{indent}        </initialValue>')
        lines.append(f'{indent}      </variable>')
    lines.append(f'{indent}    </struct>')
    lines.append(f'{indent}  </baseType>')
    lines.append(f'{indent}  <addData>')
    lines.append(xml_objectid(oid, indent + '    '))
    lines.append(f'{indent}  </addData>')
    lines.append(f'{indent}</dataType>')
    return '\n'.join(lines)

# ─────────────────────────────────────────────────────────────────────────────
# XML Generation — interfaces
# Format: <data name=".../interface"> in resource <addData> (NOT in <types>)
# ─────────────────────────────────────────────────────────────────────────────

def gen_interface_xml(info, indent='            '):
    """Generate <data name=".../interface"> XML for an INTERFACE."""
    name = info['name']
    oid  = make_oid(name)
    lines = [f'{indent}<data name="{NS_3S}/interface" handleUnknown="implementation">']
    lines.append(f'{indent}  <Interface name="{name}" ObjectId="{oid}">')
    lines.append(f'{indent}    <Methods>')

    for method in info['methods']:
        mname = method['name']
        mid   = make_oid(f'{name}.{mname}')
        lines.append(f'{indent}      <Method name="{mname}" ObjectId="{mid}">')

        iparts = []
        if method['return_type']:
            rt = st_type_to_xml(method['return_type'], indent + '              ')
            iparts.append(f'{indent}          <returnType>\n{rt}\n{indent}          </returnType>')
        for vtype, vtag in [('input_vars', 'inputVars'), ('output_vars', 'outputVars'),
                            ('inout_vars', 'inOutVars')]:
            v = xml_vars(method[vtype], vtag, indent + '          ')
            if v:
                iparts.append(v)

        if iparts:
            lines.append(f'{indent}        <interface>')
            lines.extend(iparts)
            lines.append(f'{indent}        </interface>')
        else:
            lines.append(f'{indent}        <interface />')

        lines.append(f'{indent}        <addData />')
        lines.append(f'{indent}      </Method>')

    lines.append(f'{indent}    </Methods>')
    lines.append(f'{indent}    <addData />')
    lines.append(f'{indent}  </Interface>')
    lines.append(f'{indent}</data>')
    return '\n'.join(lines)

# ─────────────────────────────────────────────────────────────────────────────
# XML Generation — POUs (FUNCTION_BLOCK / PROGRAM)
# ─────────────────────────────────────────────────────────────────────────────

def gen_method_xml(fb_name, method, indent):
    """Generate <data name=".../method"> XML for a single method."""
    mname = method['name']
    mid   = make_oid(f'{fb_name}.{mname}')
    lines = [f'{indent}<data name="{NS_3S}/method" handleUnknown="implementation">']
    lines.append(f'{indent}  <Method name="{mname}" ObjectId="{mid}">')

    iparts = []
    if method['return_type']:
        rt = st_type_to_xml(method['return_type'], indent + '          ')
        iparts.append(f'{indent}      <returnType>\n{rt}\n{indent}      </returnType>')
    for vtype, vtag in [('input_vars', 'inputVars'), ('output_vars', 'outputVars'),
                        ('inout_vars', 'inOutVars'), ('local_vars', 'localVars')]:
        v = xml_vars(method[vtype], vtag, indent + '      ')
        if v:
            iparts.append(v)

    if iparts:
        lines.append(f'{indent}    <interface>')
        lines.extend(iparts)
        lines.append(f'{indent}    </interface>')
    else:
        lines.append(f'{indent}    <interface />')

    lines.append(xml_body(method['body'], indent + '    '))
    lines.append(f'{indent}    <addData />')
    lines.append(f'{indent}  </Method>')
    lines.append(f'{indent}</data>')
    return '\n'.join(lines)


def gen_pou_xml(info, indent='              '):
    """Generate <pou> XML for a FUNCTION_BLOCK or PROGRAM."""
    name     = info['name']
    pou_type = info['pou_type']
    oid      = make_oid(name)

    lines = [f'{indent}<pou name="{name}" pouType="{pou_type}">']

    iparts = []
    if info['local_vars']:
        iparts.append(xml_vars(info['local_vars'], 'localVars', indent + '      '))
    if info['const_vars']:
        iparts.append(xml_vars(info['const_vars'], 'localVars', indent + '      ', constant=True))

    # OOP inheritance (pouinheritance in interface addData)
    iface_adddata = []
    if info.get('extends') or info.get('implements'):
        iface_adddata.append(f'{indent}      <data name="{NS_3S}/pouinheritance" handleUnknown="implementation">')
        iface_adddata.append(f'{indent}        <Inheritance>')
        if info.get('extends'):
            iface_adddata.append(f'{indent}          <Extends>{info["extends"]}</Extends>')
        for iface in info.get('implements', []):
            iface_adddata.append(f'{indent}          <Implements>{iface}</Implements>')
        iface_adddata.append(f'{indent}        </Inheritance>')
        iface_adddata.append(f'{indent}      </data>')

    if iparts or iface_adddata:
        lines.append(f'{indent}  <interface>')
        lines.extend(iparts)
        if iface_adddata:
            lines.append(f'{indent}    <addData>')
            lines.extend(iface_adddata)
            lines.append(f'{indent}    </addData>')
        lines.append(f'{indent}  </interface>')
    else:
        lines.append(f'{indent}  <interface />')

    body_code = info.get('body', '')
    if pou_type == 'program' and body_code:
        lines.append(xml_body(body_code, indent + '  '))
    else:
        lines.append(xml_body(f'// {name}' if not body_code else body_code, indent + '  '))

    lines.append(f'{indent}  <addData>')
    for method in info['methods']:
        lines.append(gen_method_xml(name, method, indent + '    '))
    lines.append(xml_objectid(oid, indent + '    '))
    lines.append(f'{indent}  </addData>')
    lines.append(f'{indent}</pou>')
    return '\n'.join(lines)

# ─────────────────────────────────────────────────────────────────────────────
# XML Generation — GVL
# ─────────────────────────────────────────────────────────────────────────────

def gen_gvl_xml(gvl_info, indent='          '):
    """Generate <globalVars> element for a GVL."""
    name        = gvl_info.get('name', 'GVL')
    oid         = make_oid(name)
    const_attr  = ' constant="true"' if gvl_info.get('is_constant') else ''
    lines = [f'{indent}<globalVars name="{name}"{const_attr}>']
    for entry in gvl_info['variables']:
        vname, vtype, vinit = entry[0], entry[1], entry[2]
        vdoc = entry[3] if len(entry) > 3 else None
        lines.append(f'{indent}  <variable name="{vname}">')
        lines.append(f'{indent}    <type>')
        lines.append(st_type_to_xml(vtype, indent + '      '))
        lines.append(f'{indent}    </type>')
        if vinit is not None:
            lines.append(f'{indent}    <initialValue>')
            lines.append(f'{indent}      <simpleValue value="{escape_xml(vinit)}" />')
            lines.append(f'{indent}    </initialValue>')
        if vdoc:
            lines.append(f'{indent}    <documentation>')
            lines.append(f'{indent}      <xhtml xmlns="{NS_XHTML}">{escape_xml(vdoc)}</xhtml>')
            lines.append(f'{indent}    </documentation>')
        lines.append(f'{indent}  </variable>')
    lines.append(f'{indent}  <addData>')
    if gvl_info.get('qualified_only'):
        lines.append(f'{indent}    <data name="{NS_3S}/attributes" handleUnknown="implementation">')
        lines.append(f'{indent}      <Attributes>')
        lines.append(f'{indent}        <Attribute Name="qualified_only" Value="" />')
        lines.append(f'{indent}      </Attributes>')
        lines.append(f'{indent}    </data>')
    lines.append(xml_objectid(oid, indent + '    '))
    lines.append(f'{indent}  </addData>')
    if gvl_info.get('file_doc'):
        lines.append(f'{indent}  <documentation>')
        lines.append(f'{indent}    <xhtml xmlns="{NS_XHTML}">{escape_xml(gvl_info["file_doc"])}</xhtml>')
        lines.append(f'{indent}  </documentation>')
    lines.append(f'{indent}</globalVars>')
    return '\n'.join(lines)

# ─────────────────────────────────────────────────────────────────────────────
# Hardware configuration extractor
# ─────────────────────────────────────────────────────────────────────────────

def extract_hw_config(ref_file: str) -> str:
    """Extract the configuration-level <addData> block (Device hardware tree)
    from an EME full-project export XML file.

    This block contains the M258/TM258 hardware description required by EME to
    recognize the import target.  It is located between </resource> and
    </configuration> in the first <configuration> element found.

    Returns the raw XML text (8-space indent) ready to embed in the template,
    or an empty string if not found.
    """
    try:
        text = Path(ref_file).read_text(encoding='utf-8')
    except OSError as e:
        print(f"  WARNING: Cannot read reference file ({e}); no hardware config embedded.")
        return ''

    # Locate the first </resource> — end of the Application resource block
    resource_close = text.find('</resource>')
    if resource_close == -1:
        print("  WARNING: </resource> not found in reference file.")
        return ''

    # Find the <addData> that immediately follows </resource> at config level
    search_start = resource_close + len('</resource>')
    adddata_open = text.find('<addData>', search_start)
    if adddata_open == -1:
        print("  WARNING: configuration-level <addData> not found in reference file.")
        return ''

    # Step back to include the leading whitespace (indentation) on the same line
    line_start = text.rfind('\n', 0, adddata_open) + 1
    adddata_open = line_start   # now includes leading spaces

    # Verify this addData actually contains the Device block
    lookahead = text[adddata_open:adddata_open + 200]
    if 'Device' not in lookahead and 'objectid' not in lookahead.lower():
        print("  WARNING: <addData> after </resource> does not look like hardware config.")
        return ''

    # Track <addData> / </addData> nesting to find the matching close
    pos   = adddata_open
    depth = 0
    end   = -1
    while pos < len(text):
        if text[pos:pos + 9] == '<addData>':
            depth += 1
            pos   += 9
        elif text[pos:pos + 10] == '<addData ':
            depth += 1
            pos   += 10
        elif text[pos:pos + 10] == '</addData>':
            depth -= 1
            if depth == 0:
                end = pos + 10
                break
            pos += 10
        else:
            pos += 1

    if end == -1:
        print("  WARNING: Could not find closing </addData> for hardware config.")
        return ''

    block = text[adddata_open:end]
    print(f"  Hardware config extracted: {block.count(chr(10))+1} lines from {ref_file}")
    return block


def extract_config_oid(hw_adddata: str) -> str:
    """Extract the configuration ObjectId from the hardware addData block.

    The configuration's own objectid is the LAST <data name=".../objectid"> element
    in the block — it appears after the Device tree closes, just before </addData>.
    """
    matches = list(re.finditer(
        r'<data name="[^"]+/objectid"[^>]*>\s*<ObjectId>([a-f0-9\-]+)</ObjectId>\s*</data>',
        hw_adddata
    ))
    if matches:
        oid = matches[-1].group(1).strip()
        print(f"  Configuration ObjectId: {oid}")
        return oid
    print("  WARNING: Could not extract configuration ObjectId from hardware block.")
    return ''


# ─────────────────────────────────────────────────────────────────────────────
# Project Structure (IDE object tree — 3S extension in project-level addData)
# ─────────────────────────────────────────────────────────────────────────────

def gen_project_structure(folder_map, indent='    ', config_name='Application', cfg_oid=None,
                          gvl_names=None):
    """Generate <ProjectStructure> 3S extension for the IDE folder tree.

    Mirrors the src/ directory structure as EME folders under Application.
    All GVLs are placed at the Application root level.

    cfg_oid:   real ObjectId for the configuration node (from hardware reference);
               if None, a deterministic UUID is generated from config_name.
    gvl_names: list of GVL names to emit (e.g. ['GVL', 'GVL_Config']).
               Defaults to ['GVL'] if not provided.
    """
    app_oid   = make_oid('Application')
    if cfg_oid is None:
        cfg_oid = make_oid(config_name)
    if not gvl_names:
        gvl_names = ['GVL']

    def _emit_folder(folder_path, depth_indent):
        """Recursively emit <Folder> with sub-folders then objects."""
        folder_name = folder_path.split('/')[-1] if '/' in folder_path else folder_path
        result = [f'{depth_indent}<Folder Name="{folder_name}">']
        prefix = folder_path + '/'
        # Sub-folders first (sorted)
        for child in sorted(k for k in folder_map
                            if k.startswith(prefix) and '/' not in k[len(prefix):]):
            result.append(_emit_folder(child, depth_indent + '  '))
        # Then objects in this folder
        for item in folder_map.get(folder_path, []):
            result.append(_gen_object_tree(item, depth_indent + '  '))
        result.append(f'{depth_indent}</Folder>')
        return '\n'.join(result)

    lines = [f'{indent}<data name="{NS_3S}/projectstructure" handleUnknown="discard">']
    lines.append(f'{indent}  <ProjectStructure>')
    lines.append(f'{indent}    <Object Name="{config_name}" ObjectId="{cfg_oid}">')
    lines.append(f'{indent}      <Object Name="Application" ObjectId="{app_oid}">')
    for gname in gvl_names:
        lines.append(f'{indent}        <Object Name="{gname}" ObjectId="{make_oid(gname)}" />')

    # Items at src/ root level (no sub-folder)
    for item in folder_map.get('', []):
        lines.append(_gen_object_tree(item, indent + '        '))

    # Top-level folders, sorted
    for folder in sorted(k for k in folder_map if k and '/' not in k):
        lines.append(_emit_folder(folder, indent + '        '))

    lines.append(f'{indent}      </Object>')
    lines.append(f'{indent}    </Object>')
    lines.append(f'{indent}  </ProjectStructure>')
    lines.append(f'{indent}</data>')
    return '\n'.join(lines)


def _gen_object_tree(item, indent):
    name = item['name']
    oid  = make_oid(name)
    method_oids = item.get('method_oids', [])
    if method_oids:
        lines = [f'{indent}<Object Name="{name}" ObjectId="{oid}">']
        for mname, moid in method_oids:
            lines.append(f'{indent}  <Object Name="{mname}" ObjectId="{moid}" />')
        lines.append(f'{indent}</Object>')
        return '\n'.join(lines)
    return f'{indent}<Object Name="{name}" ObjectId="{oid}" />'

# ─────────────────────────────────────────────────────────────────────────────
# Main builder
# ─────────────────────────────────────────────────────────────────────────────

def build_xml(src_dir: str, output_file: str,
              project: str = '',
              author: str = '',
              company: str = '',
              config_name: str = 'Application',
              reference_file: str = '') -> str:
    """
    Scan src_dir for .st files, parse everything, generate PLCopen XML.

    Args:
        src_dir:        Directory containing .st source files (searched recursively).
        output_file:    Destination .xml file path.
        project:        Project name embedded in XML metadata.
        author:         Author name embedded in XML metadata.
        company:        Company/organization name embedded in XML metadata.
        config_name:    PLC configuration name in EME (e.g. 'TLCC' for M258).
        reference_file: Path to a full EME project export (.xml).  When provided,
                        the hardware Device configuration is extracted from it and
                        embedded in the output so EME can match the import target.
    """
    src_path = Path(src_dir).resolve()
    if not src_path.is_dir():
        print(f"ERROR: Source directory not found: {src_path}")
        sys.exit(1)

    if not project:
        project = src_path.parent.name  # use parent of src/ as project name

    now = datetime.now().isoformat()

    # ── Discover and parse all .st files ──────────────────────────────────
    datatypes_xml = []   # raw <dataType> fragments (enums, structs)
    ifaces_xml    = []   # <data name=".../interface"> fragments
    pous_xml      = []   # raw <pou> fragments (FBs, programs)
    gvl_list      = []   # list of parsed GVL dicts (one per VAR_GLOBAL file)
    folder_map    = {}   # folder_path -> [items]

    st_files = sorted(src_path.rglob('*.st'))
    print(f"Found {len(st_files)} .st files in {src_path}\n")

    for st_file in st_files:
        rel    = st_file.relative_to(src_path)
        folder = str(rel.parent).replace('\\', '/')
        if folder == '.':
            folder = ''

        content = st_file.read_text(encoding='utf-8')
        kind    = classify_file(content)

        print(f"  [{kind:14s}] {rel}")

        if kind == 'gvl':
            gvl_list.append(parse_gvl_file(content, filename=st_file.name))

        elif kind == 'type':
            parsed_types = parse_type_file(content)
            for t in parsed_types:
                if t['kind'] == 'enum':
                    datatypes_xml.append(gen_enum_xml(t, indent='              '))    # 14sp resource/addData
                elif t['kind'] == 'struct':
                    datatypes_xml.append(gen_struct_xml(t, indent='              '))  # 14sp
                item = {'name': t['name'], 'method_oids': []}
                folder_map.setdefault(folder, []).append(item)
                print(f"               -> {t['kind']} {t['name']}")

        elif kind == 'interface':
            iface_info = parse_interface_file(content)
            ifaces_xml.append(gen_interface_xml(iface_info, indent='            '))  # 12sp resource/addData
            method_oids = [(m['name'], make_oid(f"{iface_info['name']}.{m['name']}"))
                           for m in iface_info['methods']]
            item = {'name': iface_info['name'], 'method_oids': method_oids}
            folder_map.setdefault(folder, []).append(item)
            print(f"               -> {iface_info['name']} ({len(iface_info['methods'])} methods)")

        elif kind in ('functionBlock', 'program'):
            fb_info = parse_fb_file(content)
            pous_xml.append(gen_pou_xml(fb_info, indent='              '))   # 14sp resource/addData
            method_oids = [(m['name'], make_oid(f"{fb_info['name']}.{m['name']}"))
                           for m in fb_info['methods']]
            item = {'name': fb_info['name'], 'method_oids': method_oids}
            folder_map.setdefault(folder, []).append(item)
            ext  = f' EXTENDS {fb_info["extends"]}' if fb_info.get('extends') else ''
            impl = (f' IMPLEMENTS {", ".join(fb_info["implements"])}'
                    if fb_info.get('implements') else '')
            print(f"               -> {fb_info['name']}{ext}{impl} ({len(fb_info['methods'])} methods)")

        else:
            print(f"               -> SKIPPED (unknown format)")

    # ── Hardware config from reference file (optional) ────────────────────
    if reference_file:
        hw_adddata   = extract_hw_config(reference_file)
        real_cfg_oid = extract_config_oid(hw_adddata) if hw_adddata else ''
    else:
        hw_adddata   = ''
        real_cfg_oid = ''

    # ── Build XML sections — native EME resource/addData format ───────────
    # This format preserves folder structure via ProjectStructure.
    res_oid = make_oid('Application')
    cfg_oid = make_oid(config_name)

    # GVLs as <globalVars> directly inside <resource> (10-space indent)
    gvl_xml = '\n'.join(gen_gvl_xml(g, indent='          ') for g in gvl_list)

    # Each type/pou wrapped in <data name=".../datatype|pou"> at 12sp, content at 14sp
    def _wrap_data(ns_path, content_xml):
        return (f'            <data name="{NS_3S}/{ns_path}" handleUnknown="implementation">\n'
                f'{content_xml}\n'
                f'            </data>')

    datatypes_data = '\n'.join(_wrap_data('datatype', x) for x in datatypes_xml)
    ifaces_data    = '\n'.join(ifaces_xml)   # gen_interface_xml already emits <data> at 12sp
    pous_data      = '\n'.join(_wrap_data('pou', x) for x in pous_xml)

    resource_oid_xml = (f'            <data name="{NS_3S}/objectid" handleUnknown="discard">\n'
                        f'              <ObjectId>{res_oid}</ObjectId>\n'
                        f'            </data>')

    resource_adddata = '\n'.join(
        p for p in [datatypes_data, ifaces_data, pous_data, resource_oid_xml] if p)

    # ProjectStructure in project-level addData
    # Use the real configuration ObjectId (from reference) so EME can match the tree
    structure_xml = gen_project_structure(
        folder_map,
        config_name = config_name,
        cfg_oid     = real_cfg_oid or None,
        gvl_names   = [g['name'] for g in gvl_list],
    )

    # Configuration-level addData: hardware Device tree (from reference) or minimal objectid
    if hw_adddata:
        cfg_adddata = hw_adddata
    else:
        cfg_adddata = (f'        <addData>\n'
                       f'          <data name="{NS_3S}/objectid" handleUnknown="discard">\n'
                       f'            <ObjectId>{cfg_oid}</ObjectId>\n'
                       f'          </data>\n'
                       f'        </addData>')

    # ── Assemble — native EME V19.2.3.0 format ────────────────────────────
    xml = f'''<?xml version="1.0" encoding="utf-8"?>
<project xmlns="{NS_PLCOPEN}">
  <fileHeader companyName="" productName="Machine Expert Logic Builder" productVersion="V19.2.3.0" creationDateTime="{now}" />
  <contentHeader name="{escape_xml(project)}" modificationDateTime="{now}">
    <coordinateInfo>
      <fbd>
        <scaling x="1" y="1" />
      </fbd>
      <ld>
        <scaling x="1" y="1" />
      </ld>
      <sfc>
        <scaling x="1" y="1" />
      </sfc>
    </coordinateInfo>
    <addData>
      <data name="{NS_3S}/projectinformation" handleUnknown="implementation">
        <ProjectInformation>
          <property name="CustomField01_name" type="string">CustomField01</property>
          <property name="CustomField02_name" type="string">CustomField02</property>
          <property name="CustomField03_name" type="string">CustomField03</property>
          <property name="CustomField04_name" type="string">CustomField04</property>
          <property name="CustomField05_name" type="string">CustomField05</property>
          <property name="CustomField06_name" type="string">CustomField06</property>
          <property name="CustomField07_name" type="string">CustomField07</property>
          <property name="CustomField08_name" type="string">CustomField08</property>
          <property name="CustomField09_name" type="string">CustomField09</property>
          <property name="CustomField10_name" type="string">CustomField10</property>
          <property name="Project" type="string">{escape_xml(project)}</property>
        </ProjectInformation>
      </data>
    </addData>
  </contentHeader>
  <types>
    <dataTypes />
    <pous />
  </types>
  <instances>
    <configurations>
      <configuration name="{escape_xml(config_name)}">
        <resource name="Application">
{gvl_xml}
          <addData>
{resource_adddata}
          </addData>
        </resource>
{cfg_adddata}
      </configuration>
    </configurations>
  </instances>
  <addData>
{structure_xml}
  </addData>
</project>'''

    # ── Validate ──────────────────────────────────────────────────────────
    try:
        ET.fromstring(xml.encode('utf-8'))
        print(f"\nXML validation: OK")
    except ET.ParseError as e:
        print(f"\nXML validation ERROR: {e}")
        xml_lines = xml.split('\n')
        lineno = e.position[0] if hasattr(e, 'position') else 0
        if lineno > 0 and lineno <= len(xml_lines):
            for i in range(max(0, lineno - 3), min(len(xml_lines), lineno + 2)):
                marker = '>>>' if i == lineno - 1 else '   '
                print(f"  {marker} {i+1}: {xml_lines[i]}")

    # ── Write ─────────────────────────────────────────────────────────────
    os.makedirs(os.path.dirname(os.path.abspath(output_file)), exist_ok=True)
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(xml)

    line_count = xml.count('\n') + 1
    print(f"\nOutput : {output_file}")
    print(f"Lines  : {line_count}")
    return xml

# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        prog='st2plcopen',
        description='Convert IEC 61131-3 Structured Text source files to PLCopen XML '
                    '(EcoStruxure Machine Expert / CODESYS compatible).',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  st2plcopen --src ./src --out project.xml
  st2plcopen --src ./src --out out/MyApp.xml --project MyApp --author Alice --company Acme
  st2plcopen --src ./src --config-name TLCC --out out/MyApp.xml
        """)

    parser.add_argument('--src',         required=True,
                        help='Source directory containing .st files (searched recursively)')
    parser.add_argument('--out',         required=True,
                        help='Output .xml file path')
    parser.add_argument('--project',     default='',
                        help='Project name (default: parent directory name of --src)')
    parser.add_argument('--author',      default='',
                        help='Author name embedded in XML metadata')
    parser.add_argument('--company',     default='',
                        help='Company / organization name embedded in XML metadata')
    parser.add_argument('--config-name', default='Application',
                        help='PLC configuration name in EME (default: Application). '
                             'Use the target name from your EME project, e.g. TLCC for M258.')
    parser.add_argument('--reference',   default='',
                        help='Path to a full EME project export (.xml).  The hardware Device '
                             'configuration is extracted from it so EME can match the import '
                             'target (solves the "no objects" error on selective import).')
    parser.add_argument('--version',     action='version', version=f'%(prog)s {__version__}')

    args = parser.parse_args()

    build_xml(
        src_dir        = args.src,
        output_file    = args.out,
        project        = args.project,
        author         = args.author,
        company        = args.company,
        config_name    = args.config_name,
        reference_file = args.reference,
    )


if __name__ == '__main__':
    main()
