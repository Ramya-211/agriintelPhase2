export default function PageHeader({ title, subtitle, actions }) {
  return (
    <header className="ag-page-head">
      <div>
        <h1 className="ag-page-head__title">{title}</h1>
        {subtitle && <p className="ag-page-head__sub">{subtitle}</p>}
      </div>
      {actions && <div>{actions}</div>}
    </header>
  );
}
