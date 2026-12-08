export default function Badge({
  kind,
  value,
}: {
  kind: "status" | "priority";
  value: string;
}) {
  return <span className={`badge ${kind}-${value}`}>{value}</span>;
}
