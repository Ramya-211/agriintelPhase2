export function Card({ as: Tag = 'section', variant, flush, className = '', children, ...rest }) {
  const cls = ['ag-card', variant === 'flat' && 'ag-card--flat', flush && 'ag-card--flush', className].filter(Boolean).join(' ');
  return <Tag className={cls} {...rest}>{children}</Tag>;
}

export function CardHeader({ title, subtitle, action }) {
  return (
    <div className="ag-card__head">
      <div>
        <h3 className="ag-card__title">{title}</h3>
        {subtitle && <p className="ag-card__sub">{subtitle}</p>}
      </div>
      {action}
    </div>
  );
}
