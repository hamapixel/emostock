import type { ReactNode } from 'react';

export type ResponsiveRow = { key: number | string; cells: ReactNode[] };

/** Same data and actions on desktop and mobile; no horizontally clipped table. */
export default function ResponsiveTable({headers, rows, report = false}: {headers: string[]; rows: ResponsiveRow[]; report?: boolean}) {
  return <>
    <div className={'employee-table-wrap'+(report?' report-table-wrap':'')}>
      <table className={'employee-table'+(report?' report-table':'')}>
        <thead><tr>{headers.map((header,i)=><th key={i} scope="col">{header}</th>)}</tr></thead>
        <tbody>{rows.map(row=><tr key={row.key}>{row.cells.map((cell,i)=><td key={i}>{cell}</td>)}</tr>)}</tbody>
      </table>
    </div>
    <div className="employee-cards responsive-cards">
      {rows.map(row=><article className="employee-card stock-card" key={row.key}>
        {row.cells.map((cell,i)=>{
          const action=/^(actions?|détails?)$/i.test(headers[i]||'');
          return <div className={'stock-card-field'+(i===0?' card-field-heading':'')+(action?' card-field-actions':'')} key={i}>
            {i>0&&!action&&<small>{headers[i]}</small>}
            <div>{cell}</div>
          </div>;
        })}
      </article>)}
    </div>
  </>;
}
