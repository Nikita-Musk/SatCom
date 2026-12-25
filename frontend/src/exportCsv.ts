function cell(value: string | number | null): string {
  // Русский Excel ждёт десятичную запятую и разделитель «;»
  const text = value === null ? '' : typeof value === 'number' ? String(value).replace('.', ',') : value
  return /[";\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
}

/** CSV для Excel: разделитель «;», десятичная запятая, BOM для кириллицы. */
export function toCsv(header: string[], rows: (string | number | null)[][]): string {
  const lines = [header, ...rows].map((row) => row.map(cell).join(';'))
  return '\uFEFF' + lines.join('\r\n') + '\r\n'
}

export function downloadCsv(filename: string, content: string): void {
  const url = URL.createObjectURL(new Blob([content], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}
