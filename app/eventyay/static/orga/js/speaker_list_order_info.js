/* Accessible tooltip behavior (hover, keyboard focus, and touch tap) for speaker ordering info. */

const WRAPPER_SELECTOR = '[data-speaker-order-info]'
const TOGGLE_SELECTOR = '[data-speaker-order-info-toggle]'
const TOOLTIP_SELECTOR = '[role="tooltip"]'
const VIEWPORT_PADDING = 8
const TOOLTIP_GAP = 6

const getParts = (wrapper) => {
    const button = wrapper?.querySelector(TOGGLE_SELECTOR)
    const tooltip = wrapper?.querySelector(TOOLTIP_SELECTOR)
    return { button, tooltip }
}

const resetTooltipPosition = (tooltip) => {
    if (!tooltip) return
    tooltip.classList.remove('is-fixed', 'is-above')
    tooltip.style.left = ''
    tooltip.style.top = ''
    tooltip.style.setProperty('--speaker-order-arrow-left', '')
}

const positionTooltip = (wrapper) => {
    const { button, tooltip } = getParts(wrapper)
    if (!button || !tooltip) return

    const buttonRect = button.getBoundingClientRect()
    if (buttonRect.width === 0 && buttonRect.height === 0) return

    tooltip.classList.add('is-fixed')
    tooltip.classList.remove('is-above')
    tooltip.style.left = '0px'
    tooltip.style.top = '0px'

    const tooltipRect = tooltip.getBoundingClientRect()
    const viewportWidth = document.documentElement.clientWidth || window.innerWidth
    const viewportHeight = document.documentElement.clientHeight || window.innerHeight
    const isRtl = getComputedStyle(wrapper).direction === 'rtl'

    let left = isRtl ? buttonRect.right - tooltipRect.width : buttonRect.left
    const maxLeft = Math.max(VIEWPORT_PADDING, viewportWidth - tooltipRect.width - VIEWPORT_PADDING)
    left = Math.min(Math.max(VIEWPORT_PADDING, left), maxLeft)

    const spaceBelow = viewportHeight - buttonRect.bottom - TOOLTIP_GAP - VIEWPORT_PADDING
    const placeAbove = spaceBelow < tooltipRect.height && buttonRect.top - TOOLTIP_GAP - VIEWPORT_PADDING >= tooltipRect.height
    const top = placeAbove
        ? Math.max(VIEWPORT_PADDING, buttonRect.top - TOOLTIP_GAP - tooltipRect.height)
        : buttonRect.bottom + TOOLTIP_GAP

    const buttonCenterX = buttonRect.left + buttonRect.width / 2
    const arrowLeft = Math.min(Math.max(12, buttonCenterX - left), Math.max(12, tooltipRect.width - 12))

    tooltip.classList.toggle('is-above', placeAbove)
    tooltip.style.left = `${Math.round(left)}px`
    tooltip.style.top = `${Math.round(top)}px`
    tooltip.style.setProperty('--speaker-order-arrow-left', `${Math.round(arrowLeft)}px`)
}

const isTooltipVisible = (wrapper) => {
    if (!wrapper || wrapper.classList.contains('is-dismissed')) return false
    if (wrapper.classList.contains('is-open')) return true
    if (wrapper.matches(':focus-within')) return true
    return window.matchMedia?.('(hover: hover)').matches ? wrapper.matches(':hover') : false
}

const syncExpanded = (wrapper) => {
    const { button, tooltip } = getParts(wrapper)
    if (!button) return
    const visible = isTooltipVisible(wrapper)
    button.setAttribute('aria-expanded', visible ? 'true' : 'false')
    if (visible) {
        positionTooltip(wrapper)
    } else {
        resetTooltipPosition(tooltip)
    }
}

const openTooltip = (wrapper) => {
    if (!wrapper) return
    wrapper.classList.remove('is-dismissed')
    wrapper.classList.add('is-open')
    syncExpanded(wrapper)
}

const closeTooltip = (wrapper, { dismiss = false } = {}) => {
    if (!wrapper) return
    wrapper.classList.remove('is-open')
    wrapper.classList.toggle('is-dismissed', dismiss)
    const { button, tooltip } = getParts(wrapper)
    button?.setAttribute('aria-expanded', 'false')
    resetTooltipPosition(tooltip)
}

const closeAllOtherTooltips = (activeWrapper = null) => {
    document.querySelectorAll(`${WRAPPER_SELECTOR}.is-open`).forEach((wrapper) => {
        if (wrapper !== activeWrapper) {
            closeTooltip(wrapper)
        }
    })
}

const repositionVisibleTooltips = () => {
    document.querySelectorAll(WRAPPER_SELECTOR).forEach((wrapper) => {
        if (!isTooltipVisible(wrapper)) return
        const { button } = getParts(wrapper)
        const rect = button?.getBoundingClientRect()
        if (!rect || rect.bottom < 0 || rect.top > window.innerHeight) {
            closeTooltip(wrapper)
            return
        }
        positionTooltip(wrapper)
    })
}

document.addEventListener('click', (event) => {
    const toggleButton = event.target.closest?.(TOGGLE_SELECTOR)
    if (toggleButton) {
        const wrapper = toggleButton.closest(WRAPPER_SELECTOR)
        if (!wrapper) return
        closeAllOtherTooltips(wrapper)
        if (wrapper.classList.contains('is-open')) {
            closeTooltip(wrapper, { dismiss: true })
        } else {
            openTooltip(wrapper)
        }
        return
    }

    if (!event.target.closest?.(WRAPPER_SELECTOR)) {
        document.querySelectorAll(WRAPPER_SELECTOR).forEach((wrapper) => {
            closeTooltip(wrapper)
        })
    }
})

document.addEventListener('focusin', (event) => {
    const wrapper = event.target.closest?.(WRAPPER_SELECTOR)
    if (!wrapper) return
    closeAllOtherTooltips(wrapper)
    wrapper.classList.remove('is-dismissed')
    syncExpanded(wrapper)
})

document.addEventListener('focusout', (event) => {
    const wrapper = event.target.closest?.(WRAPPER_SELECTOR)
    if (!wrapper) return
    if (event.relatedTarget && wrapper.contains(event.relatedTarget)) return
    closeTooltip(wrapper)
})

document.addEventListener('mouseover', (event) => {
    const wrapper = event.target.closest?.(WRAPPER_SELECTOR)
    if (!wrapper) return
    if (event.relatedTarget && wrapper.contains(event.relatedTarget)) return
    wrapper.classList.remove('is-dismissed')
    syncExpanded(wrapper)
})

document.addEventListener('mouseout', (event) => {
    const wrapper = event.target.closest?.(WRAPPER_SELECTOR)
    if (!wrapper) return
    if (event.relatedTarget && wrapper.contains(event.relatedTarget)) return
    wrapper.classList.remove('is-dismissed')
    syncExpanded(wrapper)
})

document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return
    document.querySelectorAll(WRAPPER_SELECTOR).forEach((wrapper) => {
        if (isTooltipVisible(wrapper) || wrapper.classList.contains('is-open')) {
            closeTooltip(wrapper, { dismiss: true })
        }
    })
})

window.addEventListener('scroll', repositionVisibleTooltips, { passive: true, capture: true })
window.addEventListener('resize', repositionVisibleTooltips, { passive: true })

document.addEventListener('eventyay:ajax-results-replaced', () => {
    repositionVisibleTooltips()
})
