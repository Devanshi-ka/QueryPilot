import { columnLabel, formatCell } from '../format.js'

export default function DataTable({ columns, rows, label, raw = false }) {
  return (
    <div className="table-scroll overflow-x-auto" tabIndex={0} role="region" aria-label={label}>
      <table className={`data-table w-full text-left text-sm${raw ? ' csv-preview' : ''}`}>
        <thead>
          <tr>
            {columns.map((column, index) => (
              <th key={index} scope="col">{raw ? column : columnLabel(column)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {row.map((value, index) => (
                <td key={index}>{raw ? value : formatCell(columns[index], value)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
