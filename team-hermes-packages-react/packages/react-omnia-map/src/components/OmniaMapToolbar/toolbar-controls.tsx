import type { IconData } from '@equinor/eds-icons'
import type { CSSProperties, ReactNode, Ref } from 'react'

export const TEAL = '#007079'
const DISABLED = '#bebebe'

type ButtonVariant = 'segment' | 'chip' | 'ghost'
type ButtonState = { active?: boolean; expanded?: boolean; disabled?: boolean }

function variantStyle(variant: ButtonVariant, { active, expanded, disabled }: ButtonState): CSSProperties {
  switch (variant) {
    case 'segment':
      return {
        flexShrink: 1,
        width: 56,
        minWidth: 40,
        height: 42,
        background: active ? (disabled ? DISABLED : TEAL) : 'white',
        color: active ? 'white' : disabled ? DISABLED : TEAL,
      }
    case 'chip':
      return {
        gap: 2,
        height: 36,
        padding: '0 6px 0 10px',
        borderRadius: 4,
        background: expanded ? '#eaeaea' : '#f7f7f7',
        color: disabled ? DISABLED : '#3d3d3d',
      }
    case 'ghost':
      return {
        minWidth: 44,
        height: 44,
        padding: '0 10px',
        borderRadius: 4,
        background: 'transparent',
        color: disabled ? DISABLED : TEAL,
        fontWeight: 500,
      }
  }
}

export function ToolButton({
  label,
  variant = 'segment',
  active,
  expanded,
  controls,
  disabled,
  onClick,
  ref,
  style,
  children,
}: ButtonState & {
  label: string
  variant?: ButtonVariant
  controls?: string
  onClick: () => void
  ref?: Ref<HTMLButtonElement>
  style?: CSSProperties
  children: ReactNode
}) {
  return (
    <button
      ref={ref}
      type="button"
      title={label}
      aria-label={label}
      aria-pressed={active}
      aria-expanded={expanded}
      aria-controls={controls}
      disabled={disabled}
      onClick={onClick}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        justifyContent: 'center',
        margin: 0,
        padding: 0,
        border: 'none',
        font: 'inherit',
        cursor: disabled ? 'default' : 'pointer',
        // Keeps the focus ring visible inside segmented groups, which clip their rounded corners.
        outlineOffset: -3,
        ...variantStyle(variant, { active, expanded, disabled }),
        ...style,
      }}
    >
      {children}
    </button>
  )
}

/** Buttons sharing one outline; the teal background shows through the gaps as dividers. */
export function SegmentedGroup({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div
      role="group"
      aria-label={label}
      style={{
        display: 'flex',
        gap: 1,
        minWidth: 0,
        border: `1px solid ${TEAL}`,
        borderRadius: 6,
        overflow: 'hidden',
        background: TEAL,
      }}
    >
      {children}
    </div>
  )
}

/** Renders an icon from `@equinor/eds-icons` without requiring the EDS React library. */
export function EdsIcon({ data, size = 24 }: { data: IconData; size?: number }) {
  const paths = Array.isArray(data.svgPathData) ? data.svgPathData : [data.svgPathData]
  return (
    <svg
      width={size}
      height={size}
      viewBox={`0 0 ${data.width} ${data.height}`}
      fill="currentColor"
      aria-hidden="true"
      focusable="false"
      style={{ display: 'block' }}
    >
      {paths.map((path) => (
        <path key={path} d={path} fillRule="evenodd" clipRule="evenodd" />
      ))}
    </svg>
  )
}
