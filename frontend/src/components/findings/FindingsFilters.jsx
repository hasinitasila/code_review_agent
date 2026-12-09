import { CATEGORIES } from './severityMeta'
import { Popover } from '../ui/Popover'

export function FindingsFilters({
  searchText, onSearchTextChange, groupBy, onGroupByChange, sortBy, onSortByChange,
  selectedCategories, onToggleCategory, selectedTag, onTagChange, availableTags,
  sourceType, onSourceTypeChange, verdict, onVerdictChange, selectedFile, onFileChange,
  availableFiles, hasActiveFilters, onResetFilters, onlyFixable, onOnlyFixableChange,
  showDismissed, onShowDismissedChange,
  density = 'comfortable', onDensityChange,
}) {
  const activeCount = Number(selectedCategories.length > 0) + Number(selectedTag !== 'all') + Number(sourceType !== 'all') + Number(verdict !== 'all') + Number(selectedFile !== 'all') + Number(onlyFixable) + Number(showDismissed)
  return (
    <div className="filters-bar findings-filter-row" role="region" aria-label="Filter findings">
      <div className="filters-top-row">
        <input type="search" className="text-input search-input" aria-label="Search findings" placeholder="Search title, description, or source…" value={searchText} onChange={(event) => onSearchTextChange(event.target.value)} />
        <Popover label="View findings" trigger="View ▾">
          <label>Sort<select className="select-input organize-select" aria-label="Sort findings by" value={sortBy} onChange={(event) => onSortByChange(event.target.value)}><option value="severity">Severity</option><option value="line">Line</option><option value="category">Category</option></select></label>
          <label>Group by<select className="select-input organize-select" aria-label="Group findings by" value={groupBy} onChange={(event) => onGroupByChange(event.target.value)}><option value="none">None</option><option value="severity">Severity</option><option value="category">Category</option><option value="file">File</option><option value="source">Source</option></select></label>
          <label>Density<select className="select-input organize-select" aria-label="Finding list density" value={density} onChange={(event) => onDensityChange?.(event.target.value)}><option value="comfortable">Comfortable</option><option value="compact">Compact</option></select></label>
        </Popover>
        <Popover label="Finding filters" trigger={`Filters${activeCount ? ` · ${activeCount}` : ''} ▾`}>
          <div className="filters-popover-grid">
            <label>Source<select className="select-input organize-select" aria-label="Filter by source" value={sourceType} onChange={(event) => onSourceTypeChange(event.target.value)}><option value="all">All sources</option><option value="static">Static</option><option value="llm">LLM</option></select></label>
            <label>Verdict<select className="select-input organize-select" aria-label="Filter by verdict" value={verdict} onChange={(event) => onVerdictChange(event.target.value)}><option value="all">All verdicts</option><option value="confirmed">Confirmed</option><option value="likely">Likely</option><option value="uncertain">Uncertain</option></select></label>
            {availableTags.length > 0 && <label>Tag<select className="select-input organize-select" aria-label="Filter by tag" value={selectedTag} onChange={(event) => onTagChange(event.target.value)}><option value="all">All tags</option>{availableTags.map((tag) => <option key={tag} value={tag}>{tag}</option>)}</select></label>}
            {availableFiles.length > 1 && <label>File<select className="select-input organize-select" aria-label="Filter by file" value={selectedFile} onChange={(event) => onFileChange(event.target.value)}><option value="all">All files</option>{availableFiles.map((file) => <option key={file} value={file}>{file}</option>)}</select></label>}
          </div>
          <div className="chip-row" role="group" aria-label="Filter by category">{CATEGORIES.map((category) => <button key={category} type="button" className={`filter-chip ${selectedCategories.includes(category) ? 'active' : ''}`} aria-pressed={selectedCategories.includes(category)} onClick={() => onToggleCategory(category)}>{category}</button>)}</div>
        </Popover>
        <label className="finding-toggle"><input type="checkbox" checked={onlyFixable} onChange={(event) => onOnlyFixableChange(event.target.checked)} />Only fixable</label>
        <label className="finding-toggle"><input type="checkbox" checked={showDismissed} onChange={(event) => onShowDismissedChange(event.target.checked)} />Show dismissed</label>
        {hasActiveFilters && <button type="button" className="reset-filters-btn" onClick={onResetFilters}>Clear</button>}
      </div>
    </div>
  )
}
