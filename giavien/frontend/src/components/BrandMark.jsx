/** Hiển thị biểu trưng dùng chung trên màn hình đăng nhập và khung ứng dụng Gia Viên. */
export default function BrandMark({ className = "", title = "Gia Viên" }) {
  return (
    <svg
      className={className}
      viewBox="0 0 48 48"
      role="img"
      aria-label={title}
      xmlns="http://www.w3.org/2000/svg"
    >
      <path d="M24 3.5 41 13v18L24 44.5 7 31V13L24 3.5Z" fill="#a92732" />
      <path
        d="M24 7.2 37.6 15v14.1L24 40.2 10.4 29.1V15L24 7.2Z"
        fill="none"
        stroke="rgba(255,255,255,.3)"
        strokeWidth="1.2"
      />
      <path
        d="m24 10.8 1.5 3.1 3.4.5-2.5 2.4.6 3.4-3-1.6-3 1.6.6-3.4-2.5-2.4 3.4-.5L24 10.8Z"
        fill="#efd16f"
      />
      <path
        d="M15.2 30.9V27h3.1v3.9m2.2 0V23h3.1v7.9m2.2 0v-5.8h3.1v5.8m2.2 0V20.8h3.1v10.1"
        fill="none"
        stroke="#fff4c8"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth="2"
      />
      <path
        d="M14.5 34h19"
        fill="none"
        stroke="#fff4c8"
        strokeLinecap="round"
        strokeWidth="2"
      />
    </svg>
  );
}
