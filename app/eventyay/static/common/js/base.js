/* This file will be loaded on all pretalx pages.
 * It will be loaded before all other scripts. */

/* This function makes sure a given function is run after the DOM is fully loaded. */
const onReady = (fn) => {
    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", fn)
    } else {
        fn()
    }
}

const DROPDOWN_OVERFLOW_MODES = new Set(["hidden", "clip", "auto", "scroll"])

/**
 * Reset inline horizontal positioning applied by alignDropdownToViewport.
 */
const resetDropdownAlignment = (panel) => {
    if (!panel) return
    panel.style.left = ""
    panel.style.right = ""
    panel.style.maxWidth = ""
}

/**
 * Keep an open dropdown panel inside both the viewport and any horizontally
 * clipping ancestor container so wider menus never get clipped or cause overflow.
 */
const alignDropdownToViewport = (panel, anchor) => {
    if (!panel || !anchor) return
    resetDropdownAlignment(panel)

    const viewportMargin = 8
    const ancestorMargin = 4
    const vw = document.documentElement.clientWidth || window.innerWidth
    let minLeft = viewportMargin
    let maxRight = vw - viewportMargin

    let current = anchor.parentElement
    while (current && current !== document.body && current !== document.documentElement) {
        const overflowX = window.getComputedStyle(current).overflowX
        if (DROPDOWN_OVERFLOW_MODES.has(overflowX) && current.clientWidth > 0) {
            const rect = current.getBoundingClientRect()
            const innerLeft = rect.left + current.clientLeft
            const innerRight = innerLeft + current.clientWidth
            if (innerRight - innerLeft > 80) {
                minLeft = Math.max(minLeft, innerLeft + ancestorMargin)
                maxRight = Math.min(maxRight, innerRight - ancestorMargin)
            }
        }
        current = current.parentElement
    }

    const availableWidth = Math.max(0, maxRight - minLeft)
    let panelRect = panel.getBoundingClientRect()
    const anchorRect = anchor.getBoundingClientRect()

    if (availableWidth > 0 && panelRect.width > availableWidth) {
        panel.style.maxWidth = `${Math.floor(availableWidth)}px`
        panelRect = panel.getBoundingClientRect()
    }

    if (panelRect.right > maxRight) {
        if (anchorRect.right - panelRect.width >= minLeft) {
            panel.style.left = "auto"
            panel.style.right = "0"
        } else {
            const targetLeft = Math.max(minLeft, maxRight - panelRect.width)
            panel.style.left = `${Math.round(targetLeft - anchorRect.left)}px`
            panel.style.right = "auto"
        }
    } else if (panelRect.left < minLeft) {
        const maxAllowedLeft = Math.max(minLeft, maxRight - panelRect.width)
        const targetLeft = Math.min(minLeft, maxAllowedLeft)
        panel.style.left = `${Math.round(targetLeft - anchorRect.left)}px`
        panel.style.right = "auto"
    }
}

if (typeof window !== "undefined") {
    window.eventyayAlignDropdownPanel = alignDropdownToViewport
    window.eventyayResetDropdownPanel = resetDropdownAlignment
}

onReady(() => {
    document.querySelectorAll("[data-embed-formats]").forEach((root) => {
        const choices = root.querySelectorAll("[data-embed-choice]")
        const panels = root.querySelectorAll("[data-embed-panel]")

        function show(format) {
            panels.forEach((panel) => {
                panel.hidden = panel.dataset.embedPanel !== format
            })
            choices.forEach((choice) => {
                const selected = choice.dataset.embedChoice === format
                choice.classList.toggle("active", selected)
                choice.setAttribute("aria-pressed", selected ? "true" : "false")
            })
        }

        choices.forEach((choice) => {
            choice.addEventListener("click", () => {
                show(choice.dataset.embedChoice)
            })
        })
        show("html")
    })
})
