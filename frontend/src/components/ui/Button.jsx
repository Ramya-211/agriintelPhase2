export default function Button({ variant = 'primary', size = 'md', loading = false, icon: Icon, children, className = '', ...rest }) {
  return (
    <button
      className={`ag-btn ag-btn--${variant} ag-btn--${size} ${className}`}
      disabled={loading || rest.disabled}
      aria-busy={loading || undefined}
      {...rest}
    >
      {loading ? <span className="ag-spinner" aria-hidden="true" /> : Icon && <Icon size={16} aria-hidden="true" />}
      {children}
    </button>
  );
}
