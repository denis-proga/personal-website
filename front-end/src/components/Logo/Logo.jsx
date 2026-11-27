function Logo({ size = 42, className }) {
  return (
    <img
      src={`${import.meta.env.BASE_URL}avatar-brand.webp`}
      width={size}
      height={size}
      className={className}
      alt="Denys Peresunko"
    />
  );
}

export default Logo;
