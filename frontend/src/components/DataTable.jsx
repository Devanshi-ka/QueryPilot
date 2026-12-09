import { columnLabel, formatCell } from '../format.js'

export default function DataTable({ columns, rows, label }) {
  return (
    <div className="table-scroll overflow-x-auto" tabIndex={0} role="region" aria-label={label}>
      <table className="data-table w-full text-left text-sm">
        <thead>
          <tr>
            {columns.map((column, index) => (
              <th key={index} scope="col">{columnLabel(column)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {row.map((value, index) => (
                <td key={index}>{formatCell(columns[index], value)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
