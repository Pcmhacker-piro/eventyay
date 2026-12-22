<template lang="pug">
.c-admin-users
	.ui-page-header
		h2 {{ $t('Users') }}
		organiser-module-nav

	.users-filters-wrapper
		.users-filter-bar
			.search-input-group
				i.mdi.mdi-magnify.search-icon(aria-hidden="true")
				input.search-input(
					type="text",
					name="search",
					:placeholder="$t('Search users')",
					:aria-label="$t('Search users')",
					v-model="search",
					autocomplete="off"
				)
				button.btn-clear-search(
					v-if="search",
					type="button",
					:aria-label="$t('Clear search')",
					:title="$t('Clear search')",
					@click="search = ''"
				)
					i.mdi.mdi-close(aria-hidden="true")
			.filter-bar-actions
				button.btn-platform-default.btn-filter-toggle(
					type="button",
					:aria-expanded="filtersOpen ? 'true' : 'false'",
					aria-controls="users-advanced-filters",
					@click="filtersOpen = !filtersOpen"
				)
					i.mdi.mdi-tune(aria-hidden="true")
					span {{ $t('Filters') }}
					span.filter-count-badge(v-if="activeFilterCount > 0") {{ activeFilterCount }}
				button.btn-platform-default.btn-reset-filters(
					type="button",
					:disabled="!hasActiveSearchOrFilters",
					:title="$t('Reset filters')",
					@click="resetFilters"
				)
					i.mdi.mdi-filter-off-outline(aria-hidden="true")
					span {{ $t('Reset filters') }}

		#users-advanced-filters.users-filter-panel(:class="{'is-collapsed': !filtersOpen}")
			.users-filter-grid
				.filter-field
					label.filter-label(for="filter-activity-status") {{ $t('Activity status') }}
					select#filter-activity-status.filter-control(v-model="activityStatus")
						option(value="all") {{ $t('All') }}
						option(value="active") {{ $t('Currently active') }}
						option(value="inactive") {{ $t('Inactive') }}
				.filter-field
					label.filter-label(for="filter-moderation-state") {{ $t('Moderation state') }}
					select#filter-moderation-state.filter-control(v-model="moderationState")
						option(value="all") {{ $t('All') }}
						option(value="normal") {{ $t('Normal') }}
						option(value="silenced") {{ $t('Silenced') }}
						option(value="banned") {{ $t('Banned') }}
				.filter-field
					label.filter-label(for="filter-ticket-status") {{ $t('Ticket status') }}
					select#filter-ticket-status.filter-control(v-model="ticketStatus")
						option(value="all") {{ $t('All') }}
						option(value="with_ticket") {{ $t('With ticket') }}
						option(value="without_ticket") {{ $t('Without ticket') }}
				.filter-field
					label.filter-label(for="filter-organization") {{ $t('Organization') }}
					input#filter-organization.filter-control(
						type="text",
						name="organization",
						:placeholder="$t('Filter by organization')",
						v-model="organization",
						autocomplete="off"
					)
				.filter-field.filter-field--daterange
					span.filter-label {{ $t('Last active') }}
					.date-range-inputs
						input#filter-last-active-from.filter-control(
							type="date",
							:max="lastActiveTo || undefined",
							:aria-label="$t('Last active from')",
							v-model="lastActiveFrom"
						)
						span.date-range-sep –
						input#filter-last-active-to.filter-control(
							type="date",
							:min="lastActiveFrom || undefined",
							:aria-label="$t('Last active to')",
							v-model="lastActiveTo"
						)

	.users-table-wrapper
		.users-list
			.header
				div(v-for="column of columns", :key="column.key", :class="column.key")
					span.column-label {{ column.label }}
					.sort-links(v-if="column.sortable")
						button.sort-link(
							v-for="direction of ['asc', 'desc']",
							:key="direction",
							type="button",
							:class="{'sort-active': orderBy === column.key && order === direction}",
							:aria-pressed="orderBy === column.key && order === direction",
							:title="sortLabel(column, direction)",
							:aria-label="sortLabel(column, direction)",
							@click="sortBy(column.key, direction)"
						)
							i.mdi(:class="direction === 'asc' ? 'mdi-menu-up' : 'mdi-menu-down'", aria-hidden="true")
			bunt-progress-circular.main-loading(v-if="users === null && !error", size="huge", :page="true")
			.empty-state.error-state(v-else-if="error")
				p {{ $t('Failed to load users') }}
				bunt-button.btn-retry(:loading="loading", @click="loadUsers") {{ $t('Retry') }}
			.empty-state(v-else-if="users.length === 0")
				p {{ hasActiveSearchOrFilters ? $t('No users match your search or filters') : $t('No users yet') }}
				button.btn-platform-default(
					v-if="hasActiveSearchOrFilters",
					type="button",
					@click="resetFilters"
				)
					i.mdi.mdi-filter-off-outline(aria-hidden="true")
					span {{ $t('Reset filters') }}
			RecycleScroller.tbody.bunt-scrollbar(v-else, ref="scroller", :class="{'is-loading': loading}", :items="users", :item-size="52", v-scrollbar.y="")
				template(#default="{item: user}")
					.user.table-row(
						tabindex="0",
						role="link",
						:aria-label="userRowAriaLabel(user)",
						@click="goToUser(user)",
						@keydown.enter.self.prevent="goToUser(user)"
					)
						.id(:title="user.id") {{ user.id }}
						.name(:title="userIdentityTitle(user)")
							avatar.avatar(:user="user", :size="24")
							.identity
								.display-name {{ user.profile.display_name || '–' }}
								.account-name(v-if="showsAccountName(user)") {{ user.account_name }}
							.ui-badge(v-for="badge in user.badges", :key="badge") {{ badge }}
						.organization(:title="user.organization || ''") {{ user.organization || '–' }}
						.email(:title="user.email || ''") {{ user.email || '–' }}
						.currently_active
							span.activity-status(:class="user.currently_active ? 'is-active' : 'is-inactive'")
								span.activity-dot(aria-hidden="true")
								span.activity-label {{ user.currently_active ? $t('Active') : $t('Inactive') }}
						.last_active(:title="user.last_login ? moment(user.last_login).format('LLLL') : ''")
							| {{ user.last_login ? moment(user.last_login).format('L LT') : '–' }}
						.ticket
							template(v-if="user.order_code && eventRouting.organizer && eventRouting.event")
								a.order-link(
									:href="orderHref(user)",
									target="_blank",
									rel="noopener noreferrer",
									:title="user.order_code",
									@click.stop
								) {{ user.order_code }}
								span.ticket-code(v-if="user.ticket_code", :title="user.ticket_code") {{ user.ticket_code }}
							span.ticket-code(v-else-if="user.ticket_code", :title="user.ticket_code") {{ user.ticket_code }}
							template(v-else) –
						.moderation_state
							span.state-pill(:class="`is-${user.moderation_state || 'normal'}`") {{ moderationLabel(user) }}
						.actions(@click.stop="")
							template(v-if="user.id !== ownUser.id")
								button.btn-action(
									v-if="canMessage",
									type="button",
									:title="$t('Message')",
									:aria-label="$t('Message')",
									@click="$store.dispatch('chat/openDirectMessage', {users: [user]})"
								)
									i.mdi.mdi-message-text-outline(aria-hidden="true")
								template(v-if="canManage")
									button.btn-action.is-danger(
										v-if="user.moderation_state !== 'banned'",
										type="button",
										:title="$t('Ban')",
										:aria-label="$t('Ban')",
										@click="promptUserAction(user, 'ban')"
									)
										i.mdi.mdi-account-cancel(aria-hidden="true")
									button.btn-action.is-warning(
										v-if="!user.moderation_state",
										type="button",
										:title="$t('Silence')",
										:aria-label="$t('Silence')",
										@click="promptUserAction(user, 'silence')"
									)
										i.mdi.mdi-volume-off(aria-hidden="true")
									button.btn-action.is-success(
										v-else,
										type="button",
										:title="reactivateLabel(user)",
										:aria-label="reactivateLabel(user)",
										@click="promptUserAction(user, 'reactivate')"
									)
										i.mdi.mdi-account-check(aria-hidden="true")
							button.btn-action(
								type="button",
								:title="$t('View details')",
								:aria-label="$t('View details')",
								@click="goToUser(user)"
							)
								i.mdi.mdi-eye-outline(aria-hidden="true")

	pagination-bar(
		v-if="users !== null && !error",
		:page="page",
		:total-pages="totalPages",
		:total="total",
		:page-size="pageSize",
		:loading="loading",
		@update:page="goToPage",
		@update:page-size="setPageSize"
	)

	transition(name="prompt")
		user-action-prompt(
			v-if="userAction && selectedUser",
			:action="userAction",
			:user="selectedUser",
			:closeDelay="0",
			@close="completedUserAction"
		)
</template>
<script>
import { mapState, mapGetters } from 'vuex'
import api from 'lib/api'
import moment from 'lib/timetravelMoment'
import Avatar from 'components/Avatar'
import UserActionPrompt from 'components/UserActionPrompt'
import OrganiserModuleNav from 'components/OrganiserModuleNav'
import PaginationBar from 'components/PaginationBar'
import debounce from 'lodash/debounce'

const DEFAULT_ORDER_BY = 'last_active'
const DEFAULT_ORDER = 'desc'
const ACTIVITY_POLL_INTERVAL = 20000

// Survives leaving the page, so coming back from a user's details restores the same view.
const savedView = {
	search: '',
	activityStatus: 'all',
	lastActiveFrom: '',
	lastActiveTo: '',
	moderationState: 'all',
	ticketStatus: 'all',
	organization: '',
	filtersOpen: true,
	page: 1,
	pageSize: 25,
	orderBy: DEFAULT_ORDER_BY,
	order: DEFAULT_ORDER
}

export default {
	name: 'AdminUsers',
	components: { Avatar, UserActionPrompt, OrganiserModuleNav, PaginationBar },
	data() {
		return {
			...savedView,
			moment,
			users: null,
			total: 0,
			totalPages: 1,
			loading: false,
			error: false,
			_unwatchConnected: null,
			_isUnmounted: false,
			_suppressFilterWatch: false,
			_activityPollTimer: null,
			_visibilityHandler: null,
			_activityRequestId: 0,
			debouncedSearch: null,
			currentSearchRequestId: 0,
			selectedUser: null,
			userAction: null
		}
	},
	computed: {
		...mapState({
			ownUser: 'user',
			world: 'world',
			connected: 'connected',
			userTimezone: 'userTimezone'
		}),
		...mapGetters(['hasPermission', 'eventRouting']),
		columns() {
			return [
				{ key: 'id', label: this.$t('ID'), sortable: true },
				{ key: 'name', label: this.$t('Name'), sortable: true },
				{ key: 'organization', label: this.$t('Organization'), sortable: true },
				{ key: 'email', label: this.$t('Email'), sortable: true },
				{ key: 'currently_active', label: this.$t('Currently active'), sortable: true },
				{ key: 'last_active', label: this.$t('Last active'), sortable: true },
				{ key: 'ticket', label: this.$t('Ticket code'), sortable: true },
				{ key: 'moderation_state', label: this.$t('Moderation state'), sortable: true },
				{ key: 'actions', label: this.$t('Actions') }
			]
		},
		liveFeatures() {
			return Object.assign({
				chat_rooms: false,
				kiosks: false,
				direct_messaging: false,
				announcements: false
			}, this.world?.live_features || window.eventyay?.liveFeatures || {})
		},
		canMessage() {
			return this.hasPermission('world:chat.direct') && this.liveFeatures.direct_messaging
		},
		canManage() {
			return this.hasPermission('world:users.manage')
		},
		activeFilterCount() {
			let count = 0
			if (this.activityStatus !== 'all') count++
			if (this.moderationState !== 'all') count++
			if (this.ticketStatus !== 'all') count++
			if (this.organization.trim()) count++
			if (this.lastActiveFrom || this.lastActiveTo) count++
			return count
		},
		hasActiveSearchOrFilters() {
			return Boolean(this.search.trim()) || this.activeFilterCount > 0
		}
	},
	watch: {
		search() {
			if (this._suppressFilterWatch) return
			// A response to the old search must not bring back its page number.
			this.currentSearchRequestId++
			this.page = 1
			this.debouncedSearch()
		},
		organization() {
			if (this._suppressFilterWatch) return
			this.currentSearchRequestId++
			this.page = 1
			this.debouncedSearch()
		},
		activityStatus() {
			if (this._suppressFilterWatch) return
			this.loadFirstPage()
		},
		moderationState() {
			if (this._suppressFilterWatch) return
			this.loadFirstPage()
		},
		ticketStatus() {
			if (this._suppressFilterWatch) return
			this.loadFirstPage()
		},
		lastActiveFrom() {
			if (this._suppressFilterWatch) return
			this.loadFirstPage()
		},
		lastActiveTo() {
			if (this._suppressFilterWatch) return
			this.loadFirstPage()
		}
	},
	async created() {
		this.debouncedSearch = debounce(this.loadFirstPage, 300)
		if (typeof window !== 'undefined' && window.innerWidth <= 768 && this.activeFilterCount === 0) {
			this.filtersOpen = false
		}
		this.setupActivityPolling()
		await this.loadUsers()
		if (!this.users) {
			this.watchConnectedForLoad()
		}
	},
	beforeUnmount() {
		this._isUnmounted = true
		this.clearConnectedWatcher()
		this.teardownActivityPolling()
		this.debouncedSearch.cancel()
		this.currentSearchRequestId++
		this._activityRequestId++
		for (const key of Object.keys(savedView)) {
			savedView[key] = this[key]
		}
	},
	methods: {
		clearConnectedWatcher() {
			if (!this._unwatchConnected) return
			this._unwatchConnected()
			this._unwatchConnected = null
		},
		watchConnectedForLoad() {
			if (this._unwatchConnected || this._isUnmounted) return
			this._unwatchConnected = this.$store.watch(
				state => state.connected,
				(connected) => {
					if (connected && !this.users) {
						this.loadUsers()
					}
				}
			)
		},
		setupActivityPolling() {
			if (typeof document !== 'undefined') {
				this._visibilityHandler = () => {
					if (document.visibilityState === 'visible' && this.users?.length && this.connected) {
						this.refreshVisibleActivity()
					}
				}
				document.addEventListener('visibilitychange', this._visibilityHandler)
			}
			this.scheduleActivityPoll()
		},
		teardownActivityPolling() {
			if (this._activityPollTimer) {
				clearTimeout(this._activityPollTimer)
				this._activityPollTimer = null
			}
			if (this._visibilityHandler && typeof document !== 'undefined') {
				document.removeEventListener('visibilitychange', this._visibilityHandler)
				this._visibilityHandler = null
			}
		},
		scheduleActivityPoll() {
			if (this._isUnmounted) return
			if (this._activityPollTimer) {
				clearTimeout(this._activityPollTimer)
			}
			this._activityPollTimer = setTimeout(async () => {
				if (this._isUnmounted) return
				if (
					(typeof document === 'undefined' || document.visibilityState === 'visible') &&
					this.connected &&
					!this.loading &&
					this.users?.length
				) {
					await this.refreshVisibleActivity()
				}
				this.scheduleActivityPoll()
			}, ACTIVITY_POLL_INTERVAL)
		},
		async refreshVisibleActivity() {
			if (!this.users?.length || !this.connected || this.loading || this._isUnmounted) return
			const requestId = ++this._activityRequestId
			const ids = this.users.map(user => user.id)
			try {
				const statuses = await api.call('user.activity_status', { ids })
				if (this._isUnmounted || requestId !== this._activityRequestId || !statuses) return
				for (const user of this.users) {
					const status = statuses[String(user.id)]
					if (!status) continue
					user.currently_active = Boolean(status.currently_active)
					user.last_login = status.last_login
				}
			} catch (e) {
				// Background refresh should never disrupt the table view.
				console.debug('Failed to refresh user activity status', e)
			}
		},
		formatDateBoundary(dateString, isEnd) {
			if (!dateString) return null
			const tz = this.userTimezone || moment.tz.guess()
			const parsed = tz
				? moment.tz(dateString, 'YYYY-MM-DD', true, tz)
				: moment(dateString, 'YYYY-MM-DD', true)
			if (!parsed.isValid()) return null
			return (isEnd ? parsed.endOf('day') : parsed.startOf('day')).toISOString()
		},
		async loadFirstPage() {
			this.debouncedSearch.cancel()
			this.page = 1
			await this.loadUsers()
		},
		async resetFilters() {
			this.debouncedSearch.cancel()
			this._suppressFilterWatch = true
			this.search = ''
			this.activityStatus = 'all'
			this.lastActiveFrom = ''
			this.lastActiveTo = ''
			this.moderationState = 'all'
			this.ticketStatus = 'all'
			this.organization = ''
			this.page = 1
			await this.$nextTick()
			this._suppressFilterWatch = false
			await this.loadUsers()
		},
		async loadUsers() {
			const requestId = ++this.currentSearchRequestId
			this._activityRequestId++
			this.loading = true
			try {
				const response = await api.call('user.list.table', {
					search: this.search.trim(),
					activity_status: this.activityStatus,
					last_active_from: this.formatDateBoundary(this.lastActiveFrom, false),
					last_active_to: this.formatDateBoundary(this.lastActiveTo, true),
					moderation_state: this.moderationState,
					ticket_status: this.ticketStatus,
					organization: this.organization.trim(),
					page: this.page,
					page_size: this.pageSize,
					order_by: this.orderBy,
					order: this.order
				})
				if (this.currentSearchRequestId !== requestId) return
				this.users = response.results
				this.total = response.total
				this.totalPages = response.total_pages
				this.page = response.page
				this.error = false
				this.$refs.scroller?.scrollToPosition(0)
			} catch (e) {
				if (this.currentSearchRequestId === requestId) {
					console.error('Failed to load users', e)
					this.error = true
				}
			} finally {
				if (this.currentSearchRequestId === requestId) {
					this.loading = false
				}
			}
		},
		async goToPage(page) {
			this.debouncedSearch.cancel()
			this.page = page
			await this.loadUsers()
		},
		async setPageSize(pageSize) {
			this.pageSize = pageSize
			await this.loadFirstPage()
		},
		async sortBy(orderBy, order) {
			if (this.orderBy === orderBy && this.order === order && !(orderBy === DEFAULT_ORDER_BY && order === DEFAULT_ORDER)) {
				this.orderBy = DEFAULT_ORDER_BY
				this.order = DEFAULT_ORDER
			} else {
				this.orderBy = orderBy
				this.order = order
			}
			await this.loadFirstPage()
		},
		sortLabel(column, direction) {
			const base = direction === 'asc'
				? this.$t('Sort by {{column}}, ascending', {column: column.label})
				: this.$t('Sort by {{column}}, descending', {column: column.label})
			if (
				this.orderBy === column.key &&
				this.order === direction &&
				!(column.key === DEFAULT_ORDER_BY && direction === DEFAULT_ORDER)
			) {
				return `${base} — ${this.$t('click to remove sorting')}`
			}
			return base
		},
		moderationLabel(user) {
			switch (user.moderation_state) {
				case 'banned': return this.$t('Banned')
				case 'silenced': return this.$t('Silenced')
				default: return this.$t('Normal')
			}
		},
		reactivateLabel(user) {
			return user.moderation_state === 'banned' ? this.$t('Unban') : this.$t('Unsilence')
		},
		orderHref(user) {
			const {organizer, event} = this.eventRouting
			return `/control/event/${encodeURIComponent(organizer)}/${encodeURIComponent(event)}/orders/${encodeURIComponent(user.order_code)}/`
		},
		goToUser(user) {
			this.$router.push({ name: 'admin:user', params: { userId: user.id } })
		},
		userIdentityTitle(user) {
			const display = (user.profile?.display_name || '').trim()
			const account = (user.account_name || '').trim()
			if (account && account !== display) return `${display} (${account})`
			return display
		},
		showsAccountName(user) {
			const display = (user.profile?.display_name || '').trim()
			const account = (user.account_name || '').trim()
			return Boolean(account && account !== display)
		},
		userRowAriaLabel(user) {
			const name = this.userIdentityTitle(user)
			return name ? `User ${name}` : `User ${user.id}`
		},
		promptUserAction(user, action) {
			this.selectedUser = user
			this.userAction = action
		},
		async completedUserAction() {
			const user = this.selectedUser
			this.userAction = null
			this.selectedUser = null
			if (!user) return

			this._latestUserRefresh = this._latestUserRefresh || {}
			const refreshId = Date.now()
			this._latestUserRefresh[user.id] = refreshId

			try {
				const updatedUser = await api.call('user.fetch', {id: user.id})
				if (this._latestUserRefresh[user.id] !== refreshId) return
				// The list may have been reloaded while the prompt was open.
				const row = this.users?.find(u => u.id === user.id)
				if (updatedUser && row) {
					row.moderation_state = updatedUser.moderation_state
				}
				// A list requested before the action would bring back the old state.
				if (this.loading) await this.loadUsers()
			} catch (e) {
				console.error('Failed to refresh user moderation state:', e)
			}
		}
	}
}
</script>
<style lang="stylus">
@import 'flex-table'

.c-admin-users
	display: flex
	flex-direction: column
	flex: auto
	min-height: 0
	min-width: 0
	width: 100%
	box-sizing: border-box
	background-color: $clr-white

	.users-filters-wrapper
		flex: none
		display: flex
		flex-direction: column
		gap: 8px
		padding: 4px 44px 12px 44px
		+below('m')
			padding: 4px 16px 12px 16px

	.users-filter-bar
		display: flex
		flex-wrap: wrap
		align-items: center
		gap: 8px

	.search-input-group
		position: relative
		flex: 1 1 260px
		min-width: 0
		display: flex
		align-items: center
		height: 34px
		background-color: #ffffff
		border: 1px solid #cccccc
		border-radius: 3px
		padding: 0 8px 0 10px
		box-sizing: border-box
		transition: border-color 0.15s ease, box-shadow 0.15s ease
		&:focus-within
			border-color: var(--color-primary, #2185d0)
			box-shadow: 0 0 0 1px var(--color-primary, #2185d0)
		.search-icon
			font-size: 16px
			color: #767676
			margin-right: 6px
			flex: none
		.search-input
			flex: 1 1 auto
			min-width: 0
			height: 100%
			border: none
			outline: none
			background: transparent
			padding: 0
			font-size: 13px
			color: #222222
			&::placeholder
				color: #767676
		.btn-clear-search
			appearance: none
			border: none
			background: transparent
			padding: 2px
			color: #767676
			cursor: pointer
			display: inline-flex
			align-items: center
			justify-content: center
			border-radius: 2px
			&:hover
				color: #222222

	.filter-bar-actions
		display: flex
		flex-wrap: wrap
		align-items: center
		gap: 8px
		flex: 0 0 auto
		+below('s')
			width: 100%
			> button
				flex: 1 1 auto

	.btn-platform-default
		appearance: none
		display: inline-flex
		align-items: center
		justify-content: center
		gap: 6px
		height: 34px
		padding: 0 12px
		border: 1px solid #cccccc
		border-radius: 3px
		background-color: #ffffff
		color: #333333
		font-size: 13px
		font-weight: 500
		line-height: 1
		cursor: pointer
		white-space: nowrap
		transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease
		.mdi
			font-size: 15px
		&:hover:not(:disabled)
			background-color: #f5f5f5
			border-color: #b5b5b5
		&:focus-visible
			outline: 2px solid var(--color-primary, #2185d0)
			outline-offset: 1px
		&:disabled
			opacity: 0.55
			cursor: not-allowed

	.filter-count-badge
		display: inline-flex
		align-items: center
		justify-content: center
		min-width: 18px
		height: 18px
		padding: 0 5px
		border-radius: 9px
		background-color: var(--color-primary, #2185d0)
		color: #ffffff
		font-size: 11px
		font-weight: 600

	.users-filter-panel
		border: 1px solid #dddddd
		border-radius: 4px
		background-color: #fafafa
		padding: 10px 12px
		&.is-collapsed
			display: none

	.users-filter-grid
		display: grid
		grid-template-columns: repeat(auto-fit, minmax(150px, 1fr))
		gap: 10px 12px
		align-items: end

	.filter-field
		display: flex
		flex-direction: column
		gap: 4px
		min-width: 0
		&.filter-field--daterange
			grid-column: span 2
			+below('s')
				grid-column: span 1

	.filter-label
		font-size: 12px
		font-weight: 600
		color: #555555
		line-height: 1.2

	.filter-control
		width: 100%
		height: 32px
		padding: 4px 8px
		box-sizing: border-box
		border: 1px solid #cccccc
		border-radius: 3px
		background-color: #ffffff
		color: #222222
		font-size: 13px
		font-family: inherit
		&:focus
			outline: none
			border-color: var(--color-primary, #2185d0)
			box-shadow: 0 0 0 1px var(--color-primary, #2185d0)

	.date-range-inputs
		display: flex
		align-items: center
		gap: 6px
		min-width: 0
		.filter-control
			flex: 1 1 0
			min-width: 0
		.date-range-sep
			flex: none
			color: #767676
		+below('xs')
			flex-direction: column
			align-items: stretch
			.date-range-sep
				display: none

	@css {
		@container admin-content (max-width: 720px) {
			.c-admin-users .users-filters-wrapper,
			.c-admin-users .users-table-wrapper {
				padding-left: 16px;
				padding-right: 16px;
			}
			.c-admin-users .users-filter-field--daterange {
				grid-column: span 1;
			}
		}
	}

	.users-table-wrapper
		flex: 1 1 auto
		display: flex
		flex-direction: column
		min-height: 0
		min-width: 0
		padding: 0 44px
		+below('m')
			padding: 0 16px

	.users-list
		flex-table()
		padding: 0
		+below('m')
			padding: 0
		font-size: 13px
		min-height: 0
		min-width: 0
		overflow-x: auto
		overflow-y: hidden
		-webkit-overflow-scrolling: touch
		> .header, > .tbody
			width: 100%
			min-width: 1080px
			box-sizing: border-box
		.tbody
			overflow-x: hidden
			overflow-y: auto
		> .header > *, .tbody .table-row > *
			flex: 1 1 0
			min-width: 0
			padding: 0 8px
			box-sizing: border-box
			overflow: hidden
			text-overflow: ellipsis
			white-space: nowrap
		> .header
			align-items: center
			height: auto
			min-height: 44px
			font-size: 13px
			line-height: 1.3
			> *
				display: flex
				align-items: center
				white-space: normal
				overflow: visible
			// A long label wraps, the sort arrows stay together next to it.
			.column-label
				min-width: 0
				overflow-wrap: anywhere
			.sort-links
				display: inline-flex
				align-items: center
				flex: none
				white-space: nowrap
				margin-left: 3px
		.tbody.is-loading
			opacity: 0.5
		.user.table-row
			display: flex
			align-items: center
			height: 52px
			line-height: 1.35
			font-size: 13px
			cursor: pointer
			&:focus-visible
				outline: 2px solid var(--color-primary, #2185d0)
				outline-offset: -2px

		.sort-link
			appearance: none
			display: inline-flex
			align-items: center
			justify-content: center
			border: none
			background: transparent
			padding: 0 1px
			font-size: 16px
			line-height: 1
			color: #767676
			cursor: pointer
			&:hover, &:focus, &.sort-active
				color: var(--color-primary, #2185d0)
			&:focus-visible
				outline: 2px solid var(--color-primary, #2185d0)
				outline-offset: 1px
				border-radius: 2px

		> .header > .id, .tbody .table-row > .id
			flex: 0 0 58px
		> .header > .name, .tbody .table-row > .name
			flex: 1.3 1 150px
			min-width: 145px
		> .header > .organization, .tbody .table-row > .organization
			flex: 1.0 1 115px
			min-width: 105px
		> .header > .email, .tbody .table-row > .email
			flex: 1.4 1 165px
			min-width: 150px
		> .header > .currently_active, .tbody .table-row > .currently_active
			flex: 0 0 112px
		> .header > .last_active, .tbody .table-row > .last_active
			flex: 0 0 132px
		> .header > .ticket, .tbody .table-row > .ticket
			flex: 0.9 1 110px
			min-width: 105px
		> .header > .moderation_state, .tbody .table-row > .moderation_state
			flex: 0 0 128px
		> .header > .actions, .tbody .table-row > .actions
			flex: 0 0 140px
			overflow: visible

		.tbody .name
			display: flex
			align-items: center
			gap: 8px
			.avatar
				flex: none
			.identity
				flex: 1 1 auto
				min-width: 0
				overflow: hidden
				line-height: 1.3
			.display-name, .account-name
				overflow: hidden
				text-overflow: ellipsis
				white-space: nowrap
			.account-name
				color: #767676
				font-size: 11px
			.ui-badge
				flex: none
				max-width: 72px
				overflow: hidden
				text-overflow: ellipsis
				white-space: nowrap

		.tbody .currently_active
			display: flex
			align-items: center

		.activity-status
			display: inline-flex
			align-items: center
			gap: 6px
			font-size: 12px
			font-weight: 500
			.activity-dot
				width: 8px
				height: 8px
				border-radius: 50%
				flex: none
			&.is-active
				color: #2f6f44
				.activity-dot
					background-color: #50a167
			&.is-inactive
				color: #767676
				.activity-dot
					background-color: #b5b5b5

		.tbody .ticket
			display: flex
			flex-direction: column
			justify-content: center
			line-height: 1.3
			.order-link
				display: block
				max-width: 100%
				color: var(--color-primary, #2185d0)
				overflow: hidden
				text-overflow: ellipsis
				white-space: nowrap
				&:hover
					text-decoration: underline
			.ticket-code
				display: block
				max-width: 100%
				color: #767676
				font-family: ui-monospace, monospace
				font-size: 11px
				overflow: hidden
				text-overflow: ellipsis
				white-space: nowrap

		.state-pill
			display: inline-block
			padding: 2px 8px
			border-radius: 3px
			font-size: 12px
			font-weight: 500
			line-height: 1.4
			&.is-normal
				padding: 0
				color: #333333
				font-weight: 400
			&.is-banned
				background-color: #fdf2f2
				border: 1px solid rgba(219, 40, 40, 0.25)
				color: #db2828
			&.is-silenced
				background-color: #fff8eb
				border: 1px solid rgba(249, 165, 87, 0.45)
				color: #9a5b13

		.tbody .actions
			display: flex
			align-items: center
			gap: 4px
			cursor: default
		.btn-action
			appearance: none
			display: inline-flex
			align-items: center
			justify-content: center
			width: 28px
			height: 28px
			padding: 0
			border: 1px solid #cccccc
			border-radius: 3px
			background-color: #ffffff
			color: #333333
			font-size: 15px
			cursor: pointer
			transition: background-color 0.15s ease, border-color 0.15s ease, color 0.15s ease
			&:hover
				background-color: rgba(33, 133, 208, 0.08)
				border-color: var(--color-primary, #2185d0)
				color: var(--color-primary, #2185d0)
			&:focus-visible
				outline: 2px solid var(--color-primary, #2185d0)
				outline-offset: 1px
			&.is-danger
				border-color: #db2828
				color: #db2828
				&:hover
					background-color: #db2828
					border-color: #db2828
					color: #ffffff
			&.is-warning
				border-color: #f9a557
				color: #9a5b13
				&:hover
					background-color: #f9a557
					border-color: #f9a557
					color: #ffffff
			&.is-success
				border-color: #50a167
				color: #50a167
				&:hover
					background-color: #50a167
					border-color: #50a167
					color: #ffffff

		.main-loading
			margin: 40px auto

		.empty-state
			display: flex
			flex-direction: column
			align-items: center
			gap: 12px
			padding: 48px 16px
			color: #767676
			font-size: 14px
			text-align: center
			&.error-state
				color: #db2828
				.btn-retry
					themed-button-secondary()
</style>
