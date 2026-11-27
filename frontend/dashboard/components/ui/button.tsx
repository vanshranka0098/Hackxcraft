import * as React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { Slot } from 'radix-ui'
import { cn } from '@/lib/utils'

const buttonVariants = cva(
  'ui-btn',
  {
    variants: {
      variant: {
        default: 'ui-btn--primary',
        destructive: 'ui-btn--destructive',
        outline: 'ui-btn--outline',
        secondary: 'ui-btn--secondary',
        ghost: 'ui-btn--ghost',
        link: 'ui-btn--link',
      },
      size: {
        default: 'ui-btn--md',
        xs: 'ui-btn--xs',
        sm: 'ui-btn--sm',
        lg: 'ui-btn--lg',
        icon: 'ui-btn--icon',
      },
    },
    defaultVariants: {
      variant: 'default',
      size: 'default',
    },
  }
)

function Button({
  className,
  variant = 'default',
  size = 'default',
  asChild = false,
  ...props
}: React.ComponentProps<'button'> &
  VariantProps<typeof buttonVariants> & {
    asChild?: boolean
  }) {
  const Comp = asChild ? Slot.Root : 'button'

  return (
    <Comp
      data-variant={variant}
      data-size={size}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
}

export { Button, buttonVariants }
