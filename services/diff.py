import os
import difflib

# Extensions that support text-based diff
DIFFABLE_EXTENSIONS = {'.txt', '.cfg', '.conf', '.yaml', '.yml', '.json', '.log', '.ini', '.docx'}


def can_diff(filename):
    """Check if a file type supports diff comparison."""
    if not filename or '.' not in filename:
        return False
    ext = os.path.splitext(filename)[1].lower()
    return ext in DIFFABLE_EXTENSIONS


def extract_text(file_path, original_filename):
    """Extract text content from a file for diff comparison."""
    ext = os.path.splitext(original_filename)[1].lower()

    try:
        if ext == '.docx':
            return _extract_docx(file_path)
        else:
            with open(file_path, 'r', encoding='utf-8', errors='replace') as f:
                return f.read()
    except Exception:
        return None


def _extract_docx(file_path):
    """Extract text from a .docx file using python-docx."""
    try:
        from docx import Document
        doc = Document(file_path)
        paragraphs = []
        for para in doc.paragraphs:
            paragraphs.append(para.text)
        return '\n'.join(paragraphs)
    except Exception:
        return None


def generate_diff(version_a_path, version_a_name, version_b_path, version_b_name, mode='side_by_side'):
    """Generate HTML diff between two file versions.
    mode: 'side_by_side' or 'inline'
    """
    if not can_diff(version_a_name) or not can_diff(version_b_name):
        return None

    text_a = extract_text(version_a_path, version_a_name)
    text_b = extract_text(version_b_path, version_b_name)

    if text_a is None or text_b is None:
        return None

    lines_a = text_a.splitlines()
    lines_b = text_b.splitlines()

    if mode == 'inline':
        # Generate unified diff lines
        diff = difflib.unified_diff(
            lines_a, lines_b,
            fromfile=version_a_name,
            tofile=version_b_name,
            lineterm=''
        )
        diff_lines = list(diff)
        if not diff_lines:
            return ""  # Identical

        # Render unified diff as formatted HTML
        html_out = ['<div class="diff-unified">']
        for line in diff_lines:
            escaped = (line.replace('&', '&amp;')
                           .replace('<', '&lt;')
                           .replace('>', '&gt;'))
            if line.startswith('+++') or line.startswith('---'):
                html_out.append(f'<div class="diff-line diff-file-header">{escaped}</div>')
            elif line.startswith('@@'):
                html_out.append(f'<div class="diff-line diff-hunk-header">{escaped}</div>')
            elif line.startswith('+'):
                html_out.append(f'<div class="diff-line diff-add">{escaped}</div>')
            elif line.startswith('-'):
                html_out.append(f'<div class="diff-line diff-sub">{escaped}</div>')
            else:
                html_out.append(f'<div class="diff-line diff-context">{escaped}</div>')
        html_out.append('</div>')
        return '\n'.join(html_out)

    # Default side_by_side using HtmlDiff
    differ = difflib.HtmlDiff(wrapcolumn=60)
    html_table = differ.make_table(
        lines_a, lines_b,
        fromdesc=f'{version_a_name}',
        todesc=f'{version_b_name}',
        context=True,
        numlines=3,
    )

    return html_table
