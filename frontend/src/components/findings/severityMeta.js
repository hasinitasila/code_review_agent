export const SEVERITIES = ['critical', 'high', 'medium', 'low', 'info']
export const CATEGORIES = ['bug', 'security', 'performance', 'style']

export const SEVERITY_META = {
  critical: {
    label: 'Critical',
    icon: '!!',
    className: 'sev-critical',
    color: 'var(--sev-critical-bg)',
  },
  high: {
    label: 'High',
    icon: '!',
    className: 'sev-high',
    color: 'var(--status-danger-solid)',
  },
  medium: {
    label: 'Medium',
    icon: '▲',
    className: 'sev-medium',
    color: 'var(--status-warning-dot)',
  },
  low: {
    label: 'Low',
    icon: '•',
    className: 'sev-low',
    color: 'var(--border-strong)',
  },
  info: {
    label: 'Info',
    icon: 'i',
    className: 'sev-info',
    color: 'var(--brand-primary)',
  },
}
