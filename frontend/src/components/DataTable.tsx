import { flexRender, getCoreRowModel, useReactTable, type ColumnDef } from "@tanstack/react-table";

export function DataTable<T>({
  columns,
  data,
  onRow,
  page,
  pageCount,
  onPage,
}: {
  columns: ColumnDef<T, unknown>[];
  data: T[];
  onRow?: (row: T) => void;
  page?: number;
  pageCount?: number;
  onPage?: (page: number) => void;
}) {
  const table = useReactTable({ data, columns, getCoreRowModel: getCoreRowModel() });
  return (
    <div>
      <table>
        <thead>
          {table.getHeaderGroups().map((group) => (
            <tr key={group.id}>
              {group.headers.map((header) => (
                <th key={header.id}>{header.isPlaceholder ? null : flexRender(header.column.columnDef.header, header.getContext())}</th>
              ))}
            </tr>
          ))}
        </thead>
        <tbody>
          {table.getRowModel().rows.map((row) => (
            <tr key={row.id} className={onRow ? "cursor-pointer" : undefined} onClick={() => onRow?.(row.original)}>
              {row.getVisibleCells().map((cell) => (
                <td key={cell.id}>{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {onPage && page && pageCount ? (
        <div className="flex items-center justify-between px-4 py-3 text-sm">
          <button className="rounded-md border border-line px-3 py-1 disabled:opacity-40" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
          <span className="num">Page {page} of {pageCount}</span>
          <button className="rounded-md border border-line px-3 py-1 disabled:opacity-40" disabled={page >= pageCount} onClick={() => onPage(page + 1)}>Next</button>
        </div>
      ) : null}
    </div>
  );
}
