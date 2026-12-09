import { useRef, useState } from 'react'
import { FindingRow } from './FindingRow'

export function FindingList({
  groupedFindings,
  groupBy,
  filename,
  selectedId,
  highlightedRange,
  onSelectFinding,
  onJumpToLines,
}) {
  const flatItems = groupedFindings.flatMap((g) => g.items)
  const [focusedIndex, setFocusedIndex] = useState(0)
  const safeFocusedIndex =
    flatItems.length > 0 ? Math.min(focusedIndex, flatItems.length - 1) : 0
  const rowRefs = useRef([])

  function handleKeyDown(event) {
    if (flatItems.length === 0) {
      return
    }
    if (event.key === 'j' || event.key === 'ArrowDown') {
      event.preventDefault()
      const next = Math.min(flatItems.length - 1, safeFocusedIndex + 1)
      setFocusedIndex(next)
      rowRefs.current[next]?.focus()
    } else if (event.key === 'k' || event.key === 'ArrowUp') {
      event.preventDefault()
      const prev = Math.max(0, safeFocusedIndex - 1)
      setFocusedIndex(prev)
      rowRefs.current[prev]?.focus()
    } else if (event.key === 'Enter') {
      const target = flatItems[safeFocusedIndex]
      if (target) {
        event.preventDefault()
        onSelectFinding(target)
      }
    }
  }

  const groupOffsets = groupedFindings.reduce((acc, g, idx) => {
    const prevEnd = idx === 0 ? 0 : acc[idx - 1] + groupedFindings[idx - 1].items.length
    acc.push(prevEnd)
    return acc
  }, [])

  return (
    <div
      className="findings-groups"
      role="listbox"
      aria-label="Findings list"
      onKeyDown={handleKeyDown}
    >
      {groupedFindings.map((group, groupIdx) => (
        <div key={group.key} className="findings-group">
          {groupBy !== 'none' && (
            <h3 className="findings-group-heading">
              <span>{group.label}</span>
              <span className="tab-count">{group.items.length}</span>
            </h3>
          )}
          <div className="findings-list">
            {group.items.map((finding, idx) => {
              const flatIdx = groupOffsets[groupIdx] + idx
              const itemKey = finding.id || `${group.key}-finding-${idx}`
              const isCardSelected =
                (selectedId && itemKey === selectedId) ||
                (highlightedRange?.start != null &&
                  highlightedRange.start === finding.line_start)

              return (
                <FindingRow
                  key={itemKey}
                  finding={finding}
                  filename={filename}
                  isSelected={Boolean(isCardSelected)}
                  isFocused={flatIdx === safeFocusedIndex}
                  rowRef={(el) => {
                    rowRefs.current[flatIdx] = el
                  }}
                  onSelect={(event) => {
                    setFocusedIndex(flatIdx)
                    onSelectFinding(finding, event.currentTarget.closest('[data-finding-id]'))
                  }}
                  onJumpToLines={onJumpToLines}
                />
              )
            })}
          </div>
        </div>
      ))}
    </div>
  )
}
